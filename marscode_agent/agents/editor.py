from agents.agent import MarsCodeAgent
from utils.agent_util import extract_commands, extract_diffs, extract_result, append_trajectory
from utils.fence import BASH_FENCE, DIFF_FENCE, HEAD, DIVIDER, UPDATED
from utils.llm import get_llm_response
from utils.agent_util import RESULT, save_diff_description, TIME_OUT_LABEL, remove_patches_to_tests
from utils.sandbox import Sandbox
from agents.tools_config import Tools
from utils.async_p2p import run_p2p_verify
import ast
from utils.patch_vote import normalize_patch, parse_patch, majority_voting, model_select_without_voting
import concurrent.futures
import asyncio
from utils.async_p2p import run_p2p_verify_async
import time

class Editor(MarsCodeAgent):
    def __init__(self,sandbox):
        self.model_list = ["gpt-4o-2024-05-13", "aws_claude35_sonnet"]
        # self.model_list = ["aws_claude35_sonnet"]
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.patches_number = 5
        self.temperature = 0.8
        self.max_turn = 1
    def build_prompt(self):
        if self.max_turn > 1:
            init_prompt = f"""\
Act as an expert software developer. Always use best practices when coding. Respect and use existing conventions, libraries, etc that are already present in the code base. Follow the instructions below to edit code, add new feature or fix problems raised by users.

IN GOOD FORMAT: Your answer must contain Thought and Action. Editing code Action using diff block like {DIFF_FENCE[0]}  {DIFF_FENCE[1]} \n

CODE EDITING:
All changes to files must use the {DIFF_FENCE[0]}  {DIFF_FENCE[1]}  block format.
You need to provide code patch. The patch should according to the original code, indent correctly, and do not include line numbers. The format is as follows: 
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
        * If the old line(s) is empty, it is considered to be inserted at the beginning of the file. If the file does not exist, a new file will be created and the new line will be written. like:

FINAL REPORT: If you have confirmed that the issue has been successfully solved, You should return your answer as following format:
### Explanation: I have successfully solved the problem by ...
### Result: succeed

IMPORTANT TIPS: 
        * Each round of reply can only one {DIFF_FENCE[0]}  {DIFF_FENCE[1]} block, which means Each round of your answers contain only *ONE* action!
        * If the problem statements suggest you to add some test cases, please omit them! Do not modeify test files!
"""
        if self.max_turn == 1:
            init_prompt = f"""\
Act as an expert software developer. Always use best practices when coding. Respect and use existing conventions, libraries, etc that are already present in the code base. Follow the instructions below to edit code, add new feature or fix problems raised by users.

IN GOOD FORMAT: Your answer must contain Thought and Action. Editing code Action using diff block like {DIFF_FENCE[0]}  {DIFF_FENCE[1]} \n

CODE EDITING:
All changes to files must use the {DIFF_FENCE[0]}  {DIFF_FENCE[1]}  block format.
You need to provide code patch. The patch should according to the original code, indent correctly, and do not include line numbers. The format is as follows: 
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
    exact copy of old line(s) you would like to change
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
        * If the old line(s) is empty, it is considered to be inserted at the beginning of the file. If the file does not exist, a new file will be created and the new line will be written. like:

IMPORTANT TIPS: 
        * Please provide all the patches at once in one round of your answer. You only have one chance to complete this task. Include you patches in ONE {DIFF_FENCE[0]}  {DIFF_FENCE[1]}  block!
        * If the problem statements suggest you to add some test cases, please omit them! Do not modeify test files!
"""

        return init_prompt


    def run(self, project_path, issue, trajectory, instance_id, related_code=None, dynamic_generated_patch=None):
        cost_tokens = 0
        cost_time_generate = 0
        cost_time_p2p = 0
        
        def process_model_batch_generation(model):
            current_tokens = 0
            candidate_list = []
            temperature = self.temperature

            # 重置仓库代码
            self.sandbox_session.execute(f"reset_repository -p {project_path}")
            self.messages = []
            self.init_prompt = ''
            self.init_prompt = self.build_prompt()

            if "gpt" in model:
                system_message = {"role": "system", "content": self.init_prompt}
                self.messages.append(system_message)
                user_message = {"role": "user", "content": f"[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our project. The project has been installed in edit mode, do not install it repeatedly. Here's the issue text:\n{issue}\n"}
                self.messages.append(user_message)
                if related_code:
                    user_message = {"role": "system", "content": "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code}
                    self.messages.append(user_message)
            else:
                assert("claude" in model)
                claude_prompt = f"{self.init_prompt}\n[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our project. The project has been installed in edit mode, do not install it repeatedly. Here's the issue text:\n{issue}\n"
                if related_code:
                    claude_prompt += "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code

                user_message = {"role": "user", "content": claude_prompt}
                self.messages.append(user_message)

            # 第一次生成令temperature=0
            temperature = 0
            editor_answer1_list, usage = get_llm_response(model, self.messages, temperature)
            editor_answer1 = editor_answer1_list[0]
            current_tokens += usage["total_tokens"]

            temperature = self.temperature
            if "gpt" in model:
                editor_answer_n, usage = get_llm_response(model, self.messages, temperature, n = self.patches_number - 1)
                current_tokens += usage["total_tokens"]
            else:
                editor_answer_n = []
                for i in range(self.patches_number - 1):
                    editor_answer_list, usage = get_llm_response(model, self.messages, temperature, n = 1)
                    editor_answer_n.append(editor_answer_list[0])
                    current_tokens += usage["total_tokens"]


            # 批量处理所有的editor_answer
            editor_answer_n.append(editor_answer1)
            editor_answer = f"{model}\ntemperature = 0: \n" + editor_answer1 + "\n"
            editor_answer += "temperature = {}: \n".format(temperature) + "\n".join(editor_answer_n) + "\n" 


            # 将模型回答加入记忆
            assistant_message = {"role": "assistant", "content": editor_answer}
            self.messages.append(assistant_message)
            print(f'{model} editor answer-\n', editor_answer)

            system_res = ''
            for editor_answer in editor_answer_n:
                diffs = extract_diffs(editor_answer)
                if len(diffs) == 0:
                    system_res += "ERROR! Your reply does not contain valid diff block."
                else:
                    tmp_name = save_diff_description(diffs)
                    sandbox_res =  self.sandbox_session.edit(tmp_name, project_path)
                    print('sandbox_res-\n', sandbox_res)
                    system_res += sandbox_res
                    #重置session
                    if TIME_OUT_LABEL in sandbox_res:
                        self.sandbox_session =  self.sandbox.get_session()

                    original_patch = self.sandbox.get_diff_result(project_path)
                    clean_patch = remove_patches_to_tests(original_patch)
                    candidate_list.append(clean_patch)

                    # 把仓库恢复到初始状态用来提取原始代码
                    res = self.sandbox_session.execute(f"reset_repository -p {project_path}")
                    print(res)
                    print("system response-\n", system_res)

            if "gpt" in model:
                system_response = {"role": "system", "content": system_res}
            else:
                assert("claude" in model)
                system_response = {"role": "user", "content": system_res}

            self.messages.append(system_response)
            append_trajectory(trajectory,self.messages, f'editor') 

            print(f"model {model} generate {len(candidate_list)} possible patches")
            return candidate_list, current_tokens
        def process_model(model):
            current_tokens = 0
            candidate_list = []
            for k in range(self.patches_number):
                temperature = self.temperature
                if k == 1:
                    temperature = 0.0
                # 重置仓库代码
                self.sandbox_session.execute(f"reset_repository -p {project_path}")
                self.messages = []
                self.init_prompt = ''
                self.init_prompt = self.build_prompt()

                if "gpt" in model:
                    system_message = {"role": "system", "content": self.init_prompt}
                    self.messages.append(system_message)
                    user_message = {"role": "user", "content": f"[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our project. The project has been installed in edit mode, do not install it repeatedly. Here's the issue text:\n{issue}\n"}
                    self.messages.append(user_message)
                    if related_code:
                        user_message = {"role": "system", "content": "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code}
                        self.messages.append(user_message)
                else:
                    assert("claude" in model)
                    claude_prompt = f"{self.init_prompt}\n[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our project. The project has been installed in edit mode, do not install it repeatedly. Here's the issue text:\n{issue}\n"
                    if related_code:
                        claude_prompt += "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code

                    user_message = {"role": "user", "content": claude_prompt}
                    self.messages.append(user_message)

                turn = 0
                result = None
                while(turn < self.max_turn):
                    turn += 1
                    editor_answer_list, usage = get_llm_response(model, self.messages, temperature)
                    editor_answer = editor_answer_list[0]
                    current_tokens += usage["total_tokens"]
                    # 将模型回答加入记忆
                    assistant_message = {"role": "assistant", "content": editor_answer}
                    self.messages.append(assistant_message)
                    print(f'{model} editor {k} answer-\n', editor_answer)
                    system_res = ''
                    
                    diffs = extract_diffs(editor_answer)
                    if len(diffs) == 0:
                        result = extract_result(editor_answer)
                        if not result:
                            system_res += "ERROR! Your reply does not contain valid diff block."
                        else:
                            final_answer = editor_answer
                            # 获取所有代码变更
                            original_patch = self.sandbox.get_diff_result(project_path)
                            clean_patch = remove_patches_to_tests(original_patch)
                            candidate_list.append(clean_patch)
                            break
                    else:
                        tmp_name = save_diff_description(diffs)
                        sandbox_res =  self.sandbox_session.edit(tmp_name, project_path)
                        print('sandbox_res-\n', sandbox_res)
                        system_res += sandbox_res
                        #重置session
                        if TIME_OUT_LABEL in sandbox_res:
                            self.sandbox_session =  self.sandbox.get_session()

                        print("system response-\n", system_res)
                    system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
                    if "gpt" in model:
                        system_response = {"role": "system", "content": system_res}
                    else:
                        assert("claude" in model)
                        system_response = {"role": "user", "content": system_res}

                    self.messages.append(system_response)
                append_trajectory(trajectory,self.messages, f'editor_{k}') 

            print(f"model {model} generate {len(candidate_list)} possible patches")
            return candidate_list, current_tokens

        candidate_valid_list = []
        candidate_list = [] # 两个模型的candidate list
        for model in self.model_list:
            start_time = time.time()

            if self.max_turn == 1:
                temp_candidate_list, current_tokens = process_model_batch_generation(model)
            else:
                temp_candidate_list, current_tokens = process_model(model)

            cost_tokens += current_tokens
            
            end_time = time.time()
            cost_time_generate += end_time - start_time
            candidate_list.extend(temp_candidate_list)
        
        # 解析patch
        filted_candidate_list = []
        for clean_patch in candidate_list:
            file_changes = parse_patch(clean_patch)
            if file_changes: # 如果存在变更，运行p2p验证
                filted_candidate_list.append((instance_id, clean_patch))
                print(clean_patch)
            else:
                print(clean_patch)

        start_time = time.time()
        print("gpf: ", len(filted_candidate_list))
        p2p_res_list = asyncio.run(run_p2p_verify_async(filted_candidate_list))
        print("p2p_res_list: ", p2p_res_list)
        end_time = time.time()
        cost_time_p2p += end_time - start_time
        
        # 把仓库恢复到初始状态用来提取原始代码
        res = self.sandbox_session.execute(f"reset_repository -p {project_path}")
        for i, p2p_res in enumerate(p2p_res_list):
            instance_id = filted_candidate_list[i][0]
            clean_patch = filted_candidate_list[i][1]
            if p2p_res:
                # 不再进行补丁归一化
                normalized_patch = ''
                candidate_valid_list.append((clean_patch, normalized_patch)) 

        trajectory.append({'agent': "editor", 'cost_time_generate': cost_time_generate, 'cost_time_p2p': cost_time_p2p, 'cost_tokens': cost_tokens, 'cost_time': cost_time_generate + cost_time_p2p}) 
        
        #final_patch, backup_patch = majority_voting(instance_id, issue, candidate_valid_list, dynamic_generated_patch)

        if len(candidate_valid_list) == 0:
            return "", ""

        # 直接使用模型投票，不进行多数投票
        final_patch = model_select_without_voting(issue, related_code, candidate_valid_list, 10, dynamic_generated_patch)

        res = self.sandbox_session.execute(f"reset_repository -p {project_path}")
        print(res)
        return final_patch, "" 
