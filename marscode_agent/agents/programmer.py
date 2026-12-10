from agents.agent import MarsCodeAgent
from utils.agent_util import extract_commands, extract_diffs, extract_result, append_trajectory, extract_edit_patch_num, extract_edit_plan_num
from utils.fence import BASH_FENCE, DIFF_FENCE, HEAD, DIVIDER, UPDATED
from utils.llm import get_llm_response
from utils.agent_util import RESULT, save_diff_description, TIME_OUT_LABEL, remove_patches_to_tests, extract_reproduce_judger_result
from utils.sandbox import Sandbox
from agents.tools_config import Tools
from utils.async_p2p import run_p2p_verify
import asyncio
from collections import Counter
from agents.symbol_programmer import SymbolProgrammer
from agents.symbol_planner import SymbolPlanner
import json
import time

NEED_RESET = True

class Programmer(MarsCodeAgent):
    def __init__(self,sandbox):
        self.model_list = ["aws_claude35_sonnet", "aws_claude35_sonnet", "gpt-4o-2024-05-13"]
        self.max_turn = 15
        self.temperature = 0.8
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()

    def build_prompt(self):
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
        ]
        tools_list = ""
        for tool in self.tool_lib:
            tools_list += f"{tool.value['command']} # {tool.value['description']}\n"

        init_prompt = f"""\
Act as an expert software developer. Always use best practices when coding. Respect and use existing conventions, libraries, etc that are already present in the code base. Follow the instructions below to edit code, add new feature or fix problems raised by users.

IN GOOD FORMAT: Calling CLI tools Action using bash block like {BASH_FENCE[0]} {BASH_FENCE[1]}. Editing code Action using diff block like {DIFF_FENCE[0]} {DIFF_FENCE[1]}.

CLI TOOLS: You can call CLI tools in  {BASH_FENCE[0]} ... {BASH_FENCE[1]} block as Action with a Thought. like:
### Thought: I need to search the function test_power_a in repo.
### Action:
{BASH_FENCE[0]} 
search_function_in_project -f 'test_power_a' -p '/home/swebench/test_repo'
{BASH_FENCE[1]}

The command line you generate will be run in the bash sandbox environment, and the running results will be returned to you through the system messages.
In addition to typical bash commands, You can use the tools listed below:\n{tools_list}

CODE EDITING:
All changes to files must use the {DIFF_FENCE[0]}  {DIFF_FENCE[1]}  block format.
If you want write code, you need to provide code patch. The patch should according to the original code, indent correctly, and do not include line numbers. The format is as follows: 
### Thought: Modify explanation...
### Action: 
{DIFF_FENCE[0]} 
/absolute/path/of/target.py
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
Every *SEARCH/REPLACE block must use this format:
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
        * If the old line(s) is empty, it is considered to be inserted at the beginning of the file. If the file does not exist, a new file will be created and the new line will be written.

FINAL REPORT: If you have confirmed that the issue has been successfully solved, You should return your answer as following format:
### Explanation: I have successfully solved the problem by ...
### Result: succeed

IMPORTANT TIPS: 
        * Each round of reply can only contain one {BASH_FENCE[0]} {BASH_FENCE[1]} block or one {DIFF_FENCE[0]}  {DIFF_FENCE[1]} block, which means Each round of your answers contain only *ONE* action!
        * Please submit the first command first, then after receiving the response, you can issue the second command. You are free to use any other bash communication
        * I confirm that you can solve these issues in given project. You may not shirk or refuse to perform debugging tasks for any reason!
        * If the problem statements suggest you to add some test cases, please omit them!
        * You cannot modify the duplicate program or any test files!
        * Your responsibility is to program to solve the user's issue. You are prohibited from reproducing problem, adding or running tests to verify, which is not your job! These work will be done by your colleagues.
        * Never modify test files! Never modify test files! Never modify test files! All files that start with test_* must not be modified!
"""
        return init_prompt


    def run_symbol_agent(self, project_path, issue, trajectory, instance_id ,base_commit, suspicious_code = None, reproduce_scripts=[]):          
        self.messages = []
        self.sandbox_session.execute(f"git config --global user.email \"research_center@example.com\"")
        self.sandbox_session.execute(f"git config --global user.name \"research center\"")
        valid_patch_list = []
        all_patch_list = []
        previous_plans = []
        program_limit = 3
        for i in range(0, program_limit):
            # 回到初始base_commit
            checkout_base_commit_res = self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit}")
            print(checkout_base_commit_res)
            
            print('-'*50, f"plan {i}",'-'*50)
            planner = SymbolPlanner(self.sandbox)
            # 如果没有复现脚本，转为静态方法，过往的plan不影响后续plan
            previous_plans = None
            plan_result, edit_code = planner.run_beam_search(project_path, issue, trajectory, suspicious_code, previous_plans, 2, 1)

            if not edit_code:
                print("Plan Error! No edit plan Found, try plan again")
                continue

            # 把需要编辑的代码按行后从后往前排列
            edit_code = sorted(edit_code, key=lambda x: (x['file_path'], x['start_line']))
            edit_code.reverse()
            self.snippets = edit_code
            plan_str = format_edit_plan(edit_code)

            # 如果没有提取到需要修改的片段，重新规划
            if (len(self.snippets)) == 0:
                print("Plan Error! No edit symbol Found, try plan again")
                continue

            all_snippets_valid = True
            print("Planned snippets:")
            for snippet in self.snippets:
                snippet_str = json.dumps(snippet, indent=4) 
                print(snippet_str)
                symbol_read_cmd = f'review_file -f {snippet["file_path"]} -s {snippet["start_line"]} -e {snippet["end_line"]} --line_limit'
                symbol = self.sandbox_session.execute(symbol_read_cmd)
                if '【' not in symbol:
                    print("Plan Error! contain unexist code snippet, try plan again")
                    all_snippets_valid = False
                    
                if len(snippet["edit_method"]) == 0:
                    print("Plan Error! contain empty edit plan, try plan again")
                    all_snippets_valid = False
            
            if not all_snippets_valid:
                continue
        
            all_edit_complete = True
            symbol_index = 0
            approved_patches = []
            while len(self.snippets) != 0:
                snippet = self.snippets[0]
                self.snippets.pop(0)
                symbol_read_cmd = f'review_file -f {snippet["file_path"]} -s {snippet["start_line"]} -e {snippet["end_line"]} --line_limit'
                symbol = self.sandbox_session.execute(symbol_read_cmd)
            
                print('#' * 40, "Symbol ", symbol_index + 1, '#' * 40 )
                symbol_index += 1
                print(symbol)

                edit_limit = False
                for rest_snippet in self.snippets:
                    if snippet["file_path"] == rest_snippet["file_path"]:
                        edit_limit = True

                sp = SymbolProgrammer(self.sandbox)
                edit_proposal, patch = sp.run(project_path, issue, trajectory, instance_id ,symbol, snippet["edit_method"], symbol_index, edit_limit, approved_patches)
                # 如果这个SymbolProgrammer有修改代码，即有提案产生，保存修改
                if len(patch.strip()) != 0:
                    git_commit_res = self.sandbox_session.execute(f"cd {project_path} && git commit -am \"edit symbol {symbol_index}\"")
                    print(f"git commit result: {git_commit_res}")
                    approved_patches.append({"proposal":edit_proposal, "patch": patch})
                else:
                    reset_res = self.sandbox_session.execute(f"cd {project_path} && git restore .")
                    all_edit_complete = False
                    break
                
            if not all_edit_complete:
                print("Plan Error! Fail to apply all edit plan, try plan again")
                continue
            else:
                final_patch = self.sandbox.get_diff_result(project_path, base_commit)
                if previous_plans:
                    previous_plans.append((plan_str, final_patch))

                start_time = time.time()
                p2p_res= asyncio.run(run_p2p_verify(instance_id, final_patch))
                end_time = time.time()
                cost_time_p2p = end_time - start_time
                if p2p_res:
                    all_patch_list.append((final_patch, plan_str, 0))
                    if len(reproduce_scripts) != 0:
                        pass_number = 0
                        pass_number = self.reproduce_judge(project_path, reproduce_scripts, base_commit, issue, trajectory)
                        # 如果当前patch能通过所有复现脚本，不需要再run下去了
                        # if pass_number == len(reproduce_scripts):
                        #     print(f"Current patch successfully pass all {len(reproduce_scripts)} reproduce script!")
                        #     return RESULT.SUCCEED, final_patch
                        if pass_number > 0:
                            valid_patch_list.append((final_patch, plan_str, pass_number))
                else:
                    continue
        
        # 兜底策略 如果所有reproduce都没有过/没有可用reproduce脚本，转为纯静态投票
        if len(valid_patch_list) == 0:
            print("All reproduce scripts failed! Transfer to static voting. ")
            valid_patch_list = all_patch_list
        
        if (len(valid_patch_list) == 0):
            print("No P2P passed patches generates.")
            return RESULT.FAILED, ''

        max_pass_number = max(x[2] for x in valid_patch_list)
        max_pass_patches = [(x[0],x[1]) for x in valid_patch_list if x[2] == max_pass_number]
        
        # if max_pass_number == 0:
        #     print("All reproduce scripts test failed! Transfer to static solver.")
        #     return RESULT.FAILED, ''

        for _, _, pass_number in valid_patch_list:
            print(f"pass_number: {pass_number}/{len(reproduce_scripts)}")
        
        self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit} && rm {project_path}/reproduce.py")
        self.sandbox_session.close()
        #append_trajectory(trajectory,self.messages,'programmer')

        if len(max_pass_patches) == 0:
            return RESULT.FAILED, ''
        else:
            if len(max_pass_patches) == 1:
                return RESULT.SUCCEED, max_pass_patches[0][0]
            else:
                _, index = vote_plan(issue, max_pass_patches, suspicious_code, 6)
                if index > -1:
                    return RESULT.SUCCEED, max_pass_patches[index][0]
                else:
                    return RESULT.FAILED, '' 
        

    def run(self, project_path, issue, trajectory, instance_id, base_commit, related_code=None, reproduce_scripts=[]):
        valid_patch_list = []
        for model in self.model_list:
            print("-"*50 + "Program" +"-"*50)
            self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit} && rm {project_path}/reproduce.py")
            self.messages = []
            self.init_prompt = self.build_prompt()
    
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
                user_message = {"role": "system", "content": "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code}
                self.messages.append(user_message)
        
            turn = 0
            final_patch = ''
            result = None
            while(turn < self.max_turn):
                turn += 1
                programmer_answer_list, usage = get_llm_response(model, self.messages, self.temperature)
                programmer_answer = programmer_answer_list[0]
                # 将模型回答加入记忆
                assistant_message = {"role": "assistant", "content": programmer_answer}
                self.messages.append(assistant_message)
                print('programmer answer-\n', programmer_answer)
                system_res = ''
                result = extract_result(programmer_answer)
                if result != None:
                    original_patch = self.sandbox.get_diff_result(project_path)
                    patch = remove_patches_to_tests(original_patch)

                    if patch.strip() == '':
                        system_res = "ERROR! Your Patch is empty. Please provide a patch that fixes the problem."
                    else:
                        p2p_res= asyncio.run(run_p2p_verify(instance_id, patch))
                        if p2p_res:
                            final_patch = patch
                            break
                        else:
                            system_res = """
    ERROR! The problem has not been solved yet. Your patch caused existing test cases to fail.
    Please continue to solve the problem and provide another correct patch."
    """
                            if NEED_RESET:
                                if "gpt" in model:
                                    system_response = {"role": "system", "content": system_res}
                                else:
                                    system_response = {"role": "user", "content": system_res}
                                self.messages.append(system_response)
                                assistant_message = {"role": "assistant", 
                                                    "content": f"### Thought: As current patch caused existing test cases to fail, I decide to give up all the changes I made and revert to the original code.### Action:\n```bash\nreset_repository -p {project_path}\n```"}
                                self.messages.append(assistant_message)
                            
                                system_res = self.sandbox_session.execute(f"reset_repository -p {project_path}")
                else:
                    commands = extract_commands(programmer_answer)
                    diffs = extract_diffs(programmer_answer)
                    #如果回答中同时有修改和命令，拒绝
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
                        system_res += f"ERROR! Your reply does not contain valid block or final answer. Each round of reply you can only contain one {BASH_FENCE[0]} {BASH_FENCE[1]} block or one {DIFF_FENCE[0]}  {DIFF_FENCE[1]} block"
                print("system response-\n", system_res)
                system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
                if "gpt" in model:
                    system_response = {"role": "system", "content": system_res}
                else:
                    system_response = {"role": "user", "content": system_res}
                self.messages.append(system_response)
            
            if len(final_patch) > 0:
                # 遍历每一个复现脚本
                pass_number = 0
                pass_number = self.reproduce_judge(project_path, reproduce_scripts, base_commit, issue, trajectory)

                # 如果当前patch能通过所有复现脚本，不需要再run下去了
                if pass_number == len(reproduce_scripts):
                    print(f"Current patch successfully pass all {len(reproduce_scripts)} reproduce script!")
                    return result, final_patch

                valid_patch_list.append((final_patch, pass_number))
        
        max_pass_number = max(x[1] for x in valid_patch_list)
        max_pass_patches = [x[0] for x in valid_patch_list if x[1] == max_pass_number]
        
        for _, pass_number in valid_patch_list:
            print(f"pass_number: {pass_number}/{len(reproduce_scripts)}")
        
        self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit} && rm {project_path}/reproduce.py")
        self.sandbox_session.close()
        #append_trajectory(trajectory,self.messages,'programmer')

        if max_pass_number == 0:
            return RESULT.FAILED, ''
        else:
            if len(max_pass_patches) == 1:
                return RESULT.SUCCEED, max_pass_patches[0]
            else:
                _, index = vote_patch(issue, max_pass_patches, related_code, 6)
                if index > -1:
                    return RESULT.SUCCEED, max_pass_patches[index]
                else:
                    return RESULT.FAILED, ''

    def reproduce_judge(self, project_path, reproduce_scripts, base_commit,  issue, trajectory):
        pass_number = 0
        judge_infos = []
        for reproduce_path, reproduce_content in reproduce_scripts:
            info = {}
            self.sandbox_session.execute(f"cp {reproduce_path} {project_path}/reproduce.py")
            # 接收用户的issue，运行的reproduce.py，运行结果，判断是否成功
            info["reproduce_content"] = reproduce_content
            info["reproduce_path"] = reproduce_path
            info["res_after_fix"] = self.sandbox_session.execute(f"python3 {project_path}/reproduce.py")
            judge_infos.append(info)

        system_res = self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit}")
        print("checkout base result: ", system_res)
        for info in judge_infos:
            self.sandbox_session.execute(f"cp {info['reproduce_path']} {project_path}/reproduce.py")
            info["res_before_fix"] = self.sandbox_session.execute(f"python3 {project_path}/reproduce.py")
        
        prompt_template = """
You are a professional software engineer with a strong expertise in writing reproduction scripts based on user-submitted issue descriptions.

- You will be provided with a user-submitted issue description, a corresponding reproduction script, and the output of running that script.
- You colleague thinks that he has successfully fixed the user-submitted issue as the reproduction script outputs the value as expected.
- Your job is to determine whether the issue has truly been fixed, based on the issue description, the implementation of the reproduction script, and its output.
- You should first determin whether the reproduction script accurately captures the issue mentioned and then determine whether your colleague has fixed the issue. 
- If he does return True. Otherwise, return False. Please first explain your reasoning, and then return either True or False.
- If the [OUTPUT BEFORE FIX] and [OUTPUT AFTER FIX] of the reproducing script is the same, means that the script did not accurately locate and reproduce the problem, or the issue was not fixed.
- You should return your answer as following format:
### Explanation: According to the issue description, the implementation of reproduction script and its output .... 
### Result: True / False

[ISSUE DESCRIPTION]
{}
[REPRODUCTION SCRIPT]
{}
[OUTPUT BEFORE FIX]
{}
[OUTPUT AFTER FIX]
{}
[RESPONSE]
"""
        
        for index, info in enumerate(judge_infos):
            print(f"### Reproduce Script {index}:\n")
            print("[Fix Before]:\n" + info["res_before_fix"])
            print("[Fix After]:\n" + info["res_after_fix"])
            print("-"* 50)
            if info["res_before_fix"].strip() == info["res_after_fix"].strip():
                print("Reproduce output is the same. Issue not fixed")
                continue
            else:
                print("Reproduce output difference. Issue fixed.")
                pass_number += 1

            # prompt = prompt_template.format(issue, info["reproduce_content"], info["res_before_fix"], info["res_after_fix"])
            # # 调用模型
            # messages = [{"role": "user", "content": prompt}]
            # answer_list, usage = get_llm_response("aws_claude35_sonnet", messages)
            # answer = answer_list[0]
            # print("[Judge]:\n"+answer)
            # result = extract_reproduce_judger_result(answer)
        
            # messages.append({"role": "assistant", "content": answer})

        # 去掉initial prompt
        # messages.pop(0)
        # if trajectory:
        #     append_trajectory(trajectory, messages, 'reproduce_judger')
            # if result == True:
            #     pass_number += 1
        print(f"REPRODUCE_JUDGE- {pass_number}/{len(judge_infos)}")
        return pass_number



def vote_patch(issue, patch_candidates, related_code,  sample = 10):
    if len(patch_candidates) == 0:
        return None, -1
    number = 0
    candidate_patch_str = ""
    for patch in patch_candidates:
        candidate_patch_str += f"\n[Patch {number}]: \n{patch}\n"
        candidate_patch_str += "=" * 100
        number += 1

    # 调用模型找出最优patch
    prompt = f'''
You are a professional software engineer with expertise in resolving software issues.
Your colleagues have proposed their edit patch to solve the same software engineering issue. 
Your task is to analyze the issue and their patches, to select the *ONE* that is most likely to solve the issue from these patches.
You should return your answer as following format:
### Explanation: According to the issue description and candidate patches, .... 
### Result: Patch X

If you think that all the editing patches cannot solve the issue, You should return your answer as following format:
### Explanation: According to the issue description and candidate patches, I believe all patches can not solve the issue ...
### Result: None

[ISSUE DESCRIPTION]
{issue}
[RELATED CODE]
{related_code}
[CANDIDATE PATCHES]
{candidate_patch_str}
[RESPONSE]
'''
    messages = [{"role": "user", "content": prompt}]
    print("patch voting prompt - ", prompt)
    response_list = []
    if sample == 1:
        response_list, usage = get_llm_response("aws_claude35_sonnet", messages, 0.0)
    else:
        response_list, usage = get_llm_response('gpt-4o-2024-05-13', messages, 0.0, n = int(sample/2))
        for i in range(0, int(sample/2)):
            answer, usage = get_llm_response("aws_claude35_sonnet", messages, 0.0)
            response_list.append(answer[0])

    vote_list = []
    for response in response_list:
        res = extract_edit_patch_num(response)
        if res != None:
            vote_list.append(res)
            print("Select Result: ", res)
        else:
            print("Select Result: ", "None")

    counter = Counter(vote_list)
    most_common_index, count = counter.most_common(1)[0]
    print("vote list: ", vote_list, "\nfinal vote for: ", most_common_index, "\nmax votes: ", count)
    if most_common_index == -1:
        return None, -1
    return patch_candidates[most_common_index], most_common_index

def format_edit_plan(edit_code):
    plan_str = ''
    for edit in edit_code:
        plan_str += f"* {edit['symbol_name']} {edit['file_path']} {edit['start_line']}~{edit['end_line']}:\n"
        plan_str += "   -HowtoEdit: " + edit['edit_method'] + '\n\n'
    return plan_str

def vote_plan(issue, plan_candidates, related_code,  sample = 10):
    number = 0
    candidate_plan_str = ""
    for _, plan in plan_candidates:
        candidate_plan_str += f"\n[Plan {number}]: \n{plan}\n"
        candidate_plan_str += "=" * 100
        number += 1

    # 调用模型找出最优Plan
    prompt = f'''
You are a professional software engineer with expertise in resolving software issues.
Your colleagues have proposed their edit plan to solve the same software engineering issue. 
Your task is to analyze the issue and their plans, to select the *ONE* that is most likely to solve the issue from these plans.
You should return your answer as following format:
### Explanation: According to the issue description and candidate plans, .... 
### Result: Plan X

If you think that all the editing plans cannot solve the issue, You should return your answer as following format:
### Explanation: According to the issue description and candidate plans, I believe all plans can not solve the issue ...
### Result: None

[ISSUE DESCRIPTION]
{issue}
[RELATED CODE]
{related_code}
[CANDIDATE PLANS]
{candidate_plan_str}
[RESPONSE]
'''
    messages = [{"role": "user", "content": prompt}]
    print("plan voting prompt - ", prompt)
    response_list = []
    if sample == 1:
        response_list, usage = get_llm_response("aws_claude35_sonnet", messages, 0.0)
    else:
        response_list, usage = get_llm_response('gpt-4o-2024-05-13', messages, 0.0, n = int(sample/2))
        for i in range(0, int(sample/2)):
            planner_answer, usage = get_llm_response("aws_claude35_sonnet", messages, 0.0)
            response_list.append(planner_answer[0])

    vote_list = []
    for response in response_list:
        res = extract_edit_plan_num(response)
        if res != None:
            vote_list.append(res)
            print("Select Result: ", res)
        else:
            print("Select Result: ", "None")

    counter = Counter(vote_list)
    most_common_index, count = counter.most_common(1)[0]
    print("vote list: ", vote_list, "\nfinal vote for: ", most_common_index, "\nmax votes: ", count)
    if most_common_index == -1:
        return None, -1
    return plan_candidates[most_common_index], most_common_index
