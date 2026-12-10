from agents.agent import MarsCodeAgent
from utils.agent_util import extract_commands, extract_diffs, extract_result, append_trajectory, extract_reproduce_judger_result, update_snippets
from utils.fence import BASH_FENCE, DIFF_FENCE, HEAD, DIVIDER, UPDATED
from utils.llm import get_llm_response
from utils.agent_util import APPROVAL, save_diff_description, TIME_OUT_LABEL, remove_patches_to_tests, remove_unfocus_hunk,extract_approval
from utils.sandbox import Sandbox
from agents.tools_config import Tools
from utils.async_p2p import run_p2p_verify
from agents.symbol_programmer import SymbolProgrammer
from agents.symbol_planner import SymbolPlanner
import time
import re
import json
import asyncio

def format_code_snippets(suspicious_code):
    related_symbols = suspicious_code.split("###Observesion:")
    code_snippets = []
    for snippet_str in related_symbols:
        code_snippet = {}
        if snippet_str.strip():
            numbers = re.findall('【(\d+)】', snippet_str)
            lineno = [int(i) for i in numbers] # 将数字从字符串转换为整数
            match = re.search(r'of\s+(.*?)\sis following', snippet_str)
            if match:
                file_path = match.group(1)
            else:
                continue

            # 获取最大和最小数字
            code_snippet["file_path"] = file_path
            code_snippet["symbol_name"] = ''
            code_snippet["start_line"] = min(lineno)
            code_snippet["end_line"]  = max(lineno)

            code_snippets.append(code_snippet)
    
    return code_snippets


class SymbolUser(MarsCodeAgent):
    def __init__(self,sandbox):
        self.model = "gpt-4o-2024-05-13"
        self.max_turn = 10 #每一个决策最多10轮
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.snippets = []
        self.retry_limit = 3

    def build_prompt(self):
        self.tool_lib = [
            Tools.search_class_in_project, 
            Tools.search_function_in_project,
            Tools.search_file_in_project,
            Tools.search_identifier_in_file,
            Tools.ls,
            Tools.review_file,
            Tools.review_definition,
        ]
        tools_list = ""
        for tool in self.tool_lib:
            tools_list += f"{tool.value['command']} # {tool.value['description']}\n"

        init_prompt = f"""\
Act as an expert software developer user. Always use best practices when coding. Based on the user issue (treat it as your own issue), determine whether the code editing solution can solve your issue. Follow the instructions below to approve or reject code edit plan to solve your issue.

IN GOOD FORMAT: All your answer must contain Thought and Action (or Result). Calling CLI tools Action using bash block like \`\`\`bash \`\`\`. 
WORK PROCESS: Your process for solving the problem is: Fully understand the issue and suspicious code snippets you are responsible for -> Read and understand code edits proposal and patches proposed by a software engineer -> If the edit proposal can solve your issue, approve it. If it can not solve your issue or is not related to your issue, reject it. The patch will be applied after it is approved. -> Approve or reject the next code edit proposal.

CLI TOOLS: You can call CLI tools in  {BASH_FENCE[0]} ... {BASH_FENCE[1]} block as Action with a Thought. like:
### Thought: I need to search the function test_power_a in repo.
### Action:
{BASH_FENCE[0]} 
search_function_in_project -f 'test_power_a' -p '/home/swebench/test_repo'
{BASH_FENCE[1]}

The command line you generate will be run in the bash sandbox environment, and the running results will be returned to you through the system messages.
In addition to typical bash commands, You can use the tools listed below:\n{tools_list}

REPORT: 
If you think the current proposal can solve your issue, you should return your answer as following format:
### Thought: This proposal edit ... to ..., which can solve my issue because ....
### Result: Approve

If you think the current proposal has nothing to do with your isuue or can't solve your issue, You should return your answer as following format:
### Thought:  This proposal edit ... to ..., and it not help to my issue because ....
### Result: Reject

IMPORTANT TIPS: 
        * Each round of reply can only contain one {BASH_FENCE[0]} {BASH_FENCE[1]} block or one {DIFF_FENCE[0]}  {DIFF_FENCE[1]} block, which means Each round of your answers contain only *ONE* action!
        * Please submit the first command first, then after receiving the response, you can issue the second command. You are free to use any other bash communication.
        * For each proposal, you must give a REPORT within {self.max_turn} rounds. Proposals without a REPORT beyond {self.max_turn} rounds will be approved.
        * Editing proposals that only modify or add comments but do not change the functionality of the program should be rejected!
"""
        return init_prompt


    def run(self, project_path, issue, trajectory, instance_id ,base_commit, suspicious_code = None):          
        self.messages = []
        self.sandbox_session.execute(f"git config --global user.email \"research_center@example.com\"")
        self.sandbox_session.execute(f"git config --global user.name \"research center\"")
    
        for i in range(0, 3):
            # 回到初始base_commit
            checkout_base_commit_res = self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit}")
            print(checkout_base_commit_res)
            
            print('-'*50, f"plan {i}",'-'*50)
            planner = SymbolPlanner(self.sandbox)
            # plan_result, edit_code = planner.run_best_of_N(project_path, issue, trajectory, suspicious_code)
            print("Planner Start!!!")
            plan_result, edit_code = planner.run(project_path, issue, trajectory, suspicious_code)
            # plan_result, edit_code = planner.run_beam_search(project_path, issue, trajectory, suspicious_code)

            if not edit_code:
                print("Plan Error! No edit plan Found, try plan again")
                continue

            # 把需要编辑的代码按行后从后往前排列
            edit_code = sorted(edit_code, key=lambda x: (x['file_path'], x['start_line']))
            edit_code.reverse()
            self.snippets = edit_code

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
                print("Programmer Start!!!")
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
                break
        
        final_patch = self.sandbox.get_diff_result(project_path, base_commit)

        print("final_patch-:\n", final_patch)

        #self.sandbox_session.close()
        checkout_base_commit_res = self.sandbox_session.execute(f"cd {project_path} && git checkout {base_commit}")
        
        # start_time = time.time()
        # p2p_res= asyncio.run(run_p2p_verify(instance_id, final_patch))
        # end_time = time.time()
        # cost_time_p2p = end_time - start_time
        # if p2p_res:
        #     return '', final_patch
        # else:
        #     return '', ''
        return '', final_patch
        
        