from agents.agent import MarsCodeAgent
from utils.agent_util import extract_commands, extract_result, append_trajectory
from utils.fence import BASH_FENCE
from utils.llm import get_llm_response
from utils.agent_util import RESULT, TIME_OUT_LABEL
from utils.sandbox import Sandbox
from agents.tools_config import Tools
class Tester(MarsCodeAgent):
    def __init__(self, sandbox):
        self.model = "gpt-4o-2024-05-13"
        self.max_turn = 5
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.tool_lib = [
            Tools.search_class_in_project, 
            Tools.search_function_in_project,
            #Tools.search_entity_in_project,
            Tools.search_file_in_project,
            Tools.search_identifier_in_file,
            Tools.ls,
            Tools.review_file,
            Tools.review_definition,
            Tools.run_produce
        ]
        tools_list = ""
        for tool in self.tool_lib:
            tools_list += f"{tool.value['command']} # {tool.value['description']}\n"
        self.init_prompt = f"""\
Act as an expert autonomous tester. According to the reproduction command and explanation provided to verify that the issue is fixed or not.

IN GOOD FORMAT: Calling CLI tools Action using bash block like {BASH_FENCE[0]} {BASH_FENCE[1]}.

CLI TOOLS: You can call CLI tools in  {BASH_FENCE[0]} ... {BASH_FENCE[1]} block as Action with a Thought. like:
### Thought: I need to search the function test_power_a in repo.
### Action:
{BASH_FENCE[0]} 
search_function_in_project -f 'test_power_a' -p '/home/swebench/test_repo'
{BASH_FENCE[1]}

The command line you generate will be run in the bash sandbox environment, and the running results will be returned to you through the system messages.
In addition to typical bash commands, You can use the tools listed below:\n{tools_list}

FINAL REPORT: If you have completed the testing, You should return your report as following format:
### Explanation: After my test, the problem has been successfully fixed ... / The test failed because ...
### Result: succeed/failed

IMPORTANT TIPS: 
        * Each round of reply can only contain one {BASH_FENCE[0]} {BASH_FENCE[1]} block, which means Each round of your answers contain only *ONE* action!
        * Please submit the first command first, then after receiving the response, you can issue the second command. You are free to use any other bash communication.
        * Your responsibility is testing by using provided reproduce command. You are prohibited from trying to solve the issue or modify reproduce program, which is not your job.
"""

    def run(self, project_path, issue, trajectory, related_code):
        self.messages = []
        system_message = {"role": "system", "content": self.init_prompt}
        self.messages.append(system_message)
        user_message = {"role": "user", "content": f"[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our repository. Here's the issue text:\n{issue}\n"}
        self.messages.append(user_message)
        if related_code:
            searcher_message = {"role": "system", "content": "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code}
            self.messages.append(searcher_message)
        
        turn = 0
        final_answer = ''
        result = None
        while(turn < self.max_turn):
            turn += 1
            tester_answer, usage = get_llm_response(self.model, self.messages)
            
            # 将模型回答加入记忆
            assistant_message = {"role": "assistant", "content": tester_answer}
            self.messages.append(assistant_message)

            system_res = ''
            result = extract_result(tester_answer)
            if result != None:
                final_answer = tester_answer
                break

            commands = extract_commands(tester_answer)

            if len(commands) != 0: #按顺序执行工具
                for i in range(len(commands)):
                    sandbox_res =  self.sandbox_session.execute(commands[i])
                    system_res += sandbox_res
                    #重置session
                    if TIME_OUT_LABEL in sandbox_res:
                         self.sandbox_session =  self.sandbox.get_session()
            else:
                system_res += "ERROR! Your reply does not contain valid block or final answer."

            system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
            system_response = {"role": "system", "content": system_res}
            self.messages.append(system_response)
        
        self.sandbox_session.close()
        append_trajectory(trajectory,self.messages,'tester')
        return result, final_answer