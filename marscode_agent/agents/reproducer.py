from agents.agent import MarsCodeAgent
from utils.agent_util import RESULT, extract_commands, extract_diffs, extract_result, append_trajectory, save_diff_description
from utils.fence import BASH_FENCE, DIFF_FENCE, HEAD, DIVIDER, UPDATED
from utils.llm import get_llm_response
from utils.sandbox import Sandbox
from utils.agent_util import PLAN, TIME_OUT_LABEL
from agents.tools_config import Tools
import os
import tempfile

def save_reproduce_script(text):
    temp_dir = "/tmp/reproduce"
    os.makedirs(temp_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w+', dir=temp_dir, delete=False) as temp_file:
        temp_file.write(text)
        temp_file_path = temp_file.name
        os.chmod(temp_file_path, 0o666)
    return temp_file_path

class Reproducer(MarsCodeAgent):
    def __init__(self, sandbox):
        self.model_list = ["aws_claude35_sonnet", "aws_claude35_sonnet", "gpt-4o-2024-05-13"]
        self.max_turn = 10
        self.sandbox = sandbox
        self.temperature = 0.8
        self.sandbox_session = self.sandbox.get_session()
        self.tool_lib = [
            Tools.search_class_in_project, 
            Tools.search_function_in_project,
            Tools.search_file_in_project,
            Tools.search_identifier_in_file,
            Tools.ls,
            Tools.review_file,
            Tools.review_definition,
            Tools.review_references,
            Tools.reset_repository,
            Tools.run_produce
        ]
        tools_list = ""
        for tool in self.tool_lib:
            tools_list += f"{tool.value['command']} # {tool.value['description']}\n"
        self.init_prompt = f"""\
Act as a helpful assistant tasked with writing reproduce file to reproduce a specified issue.

IN GOOD FORMAT: Calling CLI tools Action using bash block like {BASH_FENCE[0]}  {BASH_FENCE[1]}. Editing code Action using diff block like {DIFF_FENCE[0]} {DIFF_FENCE[1]}.

CLI TOOLS: You can call CLI tools in  {BASH_FENCE[0]} ... {BASH_FENCE[1]} block as Action with a Thought. like:
### Thought: I need to search the function test_power_a in repo.
### Action:
{BASH_FENCE[0]} 
search_function_in_project -f 'test_power_a' -p '/home/swebench/test_repo'
{BASH_FENCE[1]}
The command line you generate will be run in the bash sandbox environment, and the running results will be returned to you through the system messages.
In addition to typical bash commands, You can use the tools listed below:\n{tools_list}

CODE EDITING:
All changes to files must use the {DIFF_FENCE[0]} {DIFF_FENCE[1]} format.
If you want write code, you need to provide code patch. The patch should according to the original code, indent correctly, and do not include line numbers. The format is as follows: 
### Thought: Modify explanation...
### Action: 
{DIFF_FENCE[0]}
/project_root_path/reproduce.py
{HEAD}
    exact copy of old line(s) you would like to change
{DIVIDER}
    new line(s) to replace
{UPDATED}

{HEAD}
    exact copy of old line(s) you would like to change, 3~20 lines recommend!
{DIVIDER}
    new line(s) to replace
{UPDATED}
{DIFF_FENCE[1]}
Every *SEARCH/REPLACE block* must use this format:
1. The opening fence {DIFF_FENCE[0]}
2. The file path alone on a line, verbatim. No bold asterisks, no quotes around it, no escaping of characters, etc.
3. The start of search block: {HEAD}
4. A contiguous chunk of lines to search for in the existing source code
5. The dividing line: {DIVIDER}
6. The lines to replace into the source code
7. The end of the replace block: {UPDATED}
8. The closing fence: {DIFF_FENCE[1]}
Once you want to modify the code you MUST: 
        * Include *ALL* the code being searched and replaced!
        * Every *SEARCH* section must *EXACTLY MATCH* the existing source code, character for character, including all comments, docstrings, etc.
        * '{HEAD}', '{DIVIDER}' and  '{UPDATED}' symbols must be on a line by themselves and cannot be indented.
        * All code modifications must be expressed in the REPLACE format above (including delete an insert). We will find the source code with the highest matching degree in the original file and replace it. Please provide sufficient and unique old line(s) from snippet to facilitate matching.
        * If the code patch you provide is successfully applied, the differences before and after the code modification will be returned.
        * The paths of modified files must be completely absolute paths.
        * Make sure the patch you provide is indented correctly especially in python programs: The indentation of old lines is exactly the same as the original code, and the indentation of new lines is correct.
        * All patches must be based on the original code viewed by the tools, and fabricated code patch(es) is prohibited.
        * Previously successfully applied patches will modify the code, and new patches must be applied based on the current code. Please review the relevant code again then provide new patches.
        * If the old line is empty, it is considered to be inserted at the beginning of the file. If the file does not exist, a new file will be created and the new line will be written. like:
### Thought: Create reproduce.py
### Action:
{DIFF_FENCE[0]}
/project_root_path/reproduce.py
{HEAD}
{DIVIDER}
reproduce test
{UPDATED}
{DIFF_FENCE[1]}
        * You can only create reproduce.py, other files are prohibited from being created.
        * The reproduce file must be located in project root and name as 'reproduce.py'.

        
IMPORTANT TIPS: 
        * Each round of reply can only contain one {BASH_FENCE[0]} {BASH_FENCE[1]} block or one {DIFF_FENCE[0]} {DIFF_FENCE[1]} block, which means Each round of your answers contain only *ONE* action!
        * You should first check whether the issue description contains a reproduction method. If it does, just follow the method.
        * Please submit the first command first, then after receiving the response, you can issue the second command. You are free to use any other bash communication.
        * You must run your reproduce.py file before returning 'succeed' result to verify that the problem has been successfully reproduced. Only Creating a reproduce.py file does not mean that the reproduction is successful!
        * If the problem cannot be reproduced due to environmental configuration or other issues, return 'failed'.
        * If the problem statements suggest you to add some test cases, please omit them!
        * Your job is reproduce the bug described in the issue USING A NEWLY CREATED FILE NAMED `reproduce.py` in project root path. DO NOT EDIT THE CODE IN THE REPOSITORY!!!

FINAL REPORT: If you have confirmed that the problem has been successfully reproduced or cannot be reproduced, return the final report. 
If you are able to reproduce the issue successfully, please provide reproduce command and it's expected output after the issue is fixed correctly in your explanation. 
You should return your answer as following format:

### Explanation: I have successfully reproduced the problem. The reproduce file 'reproduce.py' is in the project root path. The expected output of running the reproduce program is ... / I can not reproduced the issue ...
### Result: succeed/failed
"""
    
    def run(self, project_path, issue, trajectory, related_code = None):
        reproduce_file_list = []
        for model in self.model_list:
            print("-"*50 + "Reproduce" +"-"*50)
            self.sandbox_session.execute(f"git reset --hard HEAD && rm {project_path}/reproduce.py")
            self.messages = []
            if "gpt" in model:
                system_message = {"role": "system", "content": self.init_prompt}
                self.messages.append(system_message)
                user_message = {"role": "user", "content": f"[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our project. Here's the issue text:\n{issue}\n"}
                self.messages.append(user_message)
            else:
                assert "claude" in model
                user_message = {"role": "user", "content": f"{self.init_prompt}\n[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our project. Here's the issue text:\n{issue}\n"}
                self.messages.append(user_message)

            if related_code:
                searcher_message = {"role": "system", "content": "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code}
                self.messages.append(searcher_message)
        
            turn = 0
            result = None
            while(turn < self.max_turn):
                turn += 1
                reproducer_answer_list, usage = get_llm_response(model, self.messages, self.temperature)
                reproducer_answer = reproducer_answer_list[0]
            
                # 将模型回答加入记忆
                assistant_message = {"role": "assistant", "content": reproducer_answer}
                self.messages.append(assistant_message)
                print('reproducer answer-\n', reproducer_answer)
                system_res = ''
                result = extract_result(reproducer_answer)
                if result != None:
                    reproduce_content = self.sandbox.container.exec_run(f"cat {project_path}/reproduce.py").output.decode()
                    print(f"### reproduce complete:\n {reproduce_content}")
                    break

                commands = extract_commands(reproducer_answer)
                diffs = extract_diffs(reproducer_answer)
            
                # 如果回答中同时有修改和命令，拒绝
                if len(diffs) != 0 and len(commands) != 0:
                    system_res = f"ERROR! Your reply contains both bash block and diff block, which is not accepted. Each round of your reply can only contain one {BASH_FENCE[0]} {BASH_FENCE[1]} block or one {DIFF_FENCE[0]} {DIFF_FENCE[1]} block. Each round of your answers contain only *ONE* action!"
                elif len(commands) != 0: #按顺序执行工具
                    for i in range(len(commands)):
                        sandbox_res =  self.sandbox_session.execute(commands[i])
                        system_res += sandbox_res
                        #重置session
                        if TIME_OUT_LABEL in sandbox_res:
                             self.sandbox_session =  self.sandbox.get_session()
                elif len(diffs) != 0:
                    tmp_name = save_diff_description(diffs)
                    sandbox_res =  self.sandbox_session.edit(tmp_name, project_path)
                    system_res += sandbox_res
                    #重置session
                    if TIME_OUT_LABEL in sandbox_res:
                         self.sandbox_session =  self.sandbox.get_session()
                else:
                    system_res += "ERROR! Your reply does not contain valid block or final answer."
                print("system response-\n", system_res)
                system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
                if "gpt" in model:
                    system_response = {"role": "system", "content": system_res}
                else:
                    system_response = {"role": "user", "content": system_res}
                self.messages.append(system_response)
                
            if result == RESULT.SUCCEED:
                reproduce_content = self.sandbox.container.exec_run(f"cat {project_path}/reproduce.py").output.decode()
                self.sandbox_session.execute(f"git reset --hard HEAD && rm {project_path}/reproduce.py")
            # 如果没有正常提取
                if 'No such file or directory' in reproduce_content:
                    continue
                else:
                    reproduce_path = save_reproduce_script(reproduce_content)
                    reproduce_file_list.append((reproduce_path, reproduce_content))

        self.sandbox_session.execute(f"git reset --hard HEAD && rm {project_path}/reproduce.py")
        print("valid reproduce files- ", len(reproduce_file_list))


        return result, reproduce_file_list
    