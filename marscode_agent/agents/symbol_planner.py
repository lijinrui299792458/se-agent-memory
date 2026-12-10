from agents.agent import MarsCodeAgent
from utils.agent_util import append_trajectory, extract_edit_codes, extract_edit_plan_num
# from utils.llm_openrouter import get_llm_response, parse_tool_response
from utils.llm_devgpt import get_llm_response, parse_tool_response
from utils.agent_util import TIME_OUT_LABEL, RESULT
import time
from collections import Counter
import json
from utils.beautiful_print import border_print

class SymbolPlanner(MarsCodeAgent):
    def __init__(self, sandbox):
        # self.model_list = ["anthropic/claude-3.7-sonnet:beta"]
        self.model_list = ["aws_sdk_claude37_sonnet"]
        self.max_turn = 20
        self.try_times = 1
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.tool_descriptions = """
[
    {
        "type": "function",
        "function": {
            "name": "str_replace_editor",
            "description": \"\"\"
Custom editing tool for viewing, creating and editing files
* State is persistent across command calls and discussions with the user
* If `path` is a file, `view` displays the result of applying `cat -n`. If `path` is a directory, `view` lists non-hidden files and directories up to 2 levels deep
* The `create` command cannot be used if the specified `path` already exists as a file !!! If you know that the `path` already exists, please remove it first and then perform the `create` operation!
* If a `command` generates a long output, it will be truncated and marked with `<response clipped>`
* The `undo_edit` command will revert the last edit made to the file at `path`

Notes for using the `str_replace` command:
* The `old_str` parameter should match EXACTLY one or more consecutive lines from the original file. Be mindful of whitespaces!
* If the `old_str` parameter is not unique in the file, the replacement will not be performed. Make sure to include enough context in `old_str` to make it unique
* The `new_str` parameter should contain the edited lines that should replace the `old_str`
\"\"\",
            "parameters": {
                "properties": {
                    "command": {
                        "description": "The commands to run. Allowed options are: `view`, `create`, `str_replace`, `insert`, `undo_edit`.",
                        "enum": ["view", "create", "str_replace", "insert", "undo_edit"],
                        "type": "string",
                    },
                    "file_text": {
                        "description": "Required parameter of `create` command, with the content of the file to be created.",
                        "type": "string",
                    },
                    "insert_line": {
                        "description": "Required parameter of `insert` command. The `new_str` will be inserted AFTER the line `insert_line` of `path`.",
                        "type": "integer",
                    },
                    "new_str": {
                        "description": "Optional parameter of `str_replace` command containing the new string (if not given, no string will be added). Required parameter of `insert` command containing the string to insert.",
                        "type": "string",
                    },
                    "old_str": {
                        "description": "Required parameter of `str_replace` command containing the string in `path` to replace.",
                        "type": "string",
                    },
                    "path": {
                        "description": "Absolute path to file or directory, e.g. `/repo/file.py` or `/repo`.",
                        "type": "string",
                    },
                    "view_range": {
                        "description": "Optional parameter of `view` command when `path` points to a file. If none is given, the full file is shown. If provided, the file will be shown in the indicated line number range, e.g. [11, 12] will show lines 11 and 12. Indexing at 1 to start. Setting `[start_line, -1]` shows all lines from `start_line` to the end of the file.",
                        "items": {"type": "integer"},
                        "type": "array",
                    },
                },
                "required": ["command", "path"],
                "type": "object",
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": \"\"\"
Run commands in a bash shell
* When invoking this tool, the contents of the "command" parameter does NOT need to be XML-escaped.
* You have access to a mirror of common linux and python packages via apt and pip.
* State is persistent across command calls and discussions with the user.
* To inspect a particular line range of a file, e.g. lines 10-25, try 'sed -n 10,25p /path/to/the/file'.
* Please avoid commands that may produce a very large amount of output.
* Please run long lived commands in the background, e.g. 'sleep 10 &' or start a server in the background.
\"\"\",
            "parameters": {
                "properties": {
                    "command": {
                        "description": "The bash command to run. Required unless the tool is being restarted.",
                        "type": "string",
                    },
                },
                "type": "object",
            }
        }
    }
]
"""

        self.init_prompt = f"""
Act as a software expert. Your job is to develop an editorial plan to solve a software engineering issue.

Code symbols include class, funtion, top-level variable and member variables etc.
If you have finalized the editing plan, Return the conclusion in the following format:
### Thought: 
I have completed the formulation of the code editing plan. I promise that I have included all necessary editing code symbols in my conclusion. I promise that my plan will incorporate the lessons learned from previous failed plans (if any) and will be substantially different from them (or improve them). The code symbols that need to be edited and their editing methods are as follows:
* symbol_1 /abs/path/to/fileA 8~18:
    - HowtoEdit: edit description ...

* symbol_2 /abs/path/to/fileB 700~713:
    - HowtoEdit: edit description ...

* symbol_3 /abs/path/to/fileC 10~32:
    - HowtoEdit: edit description ...

### Result: succeed

Each element in the your conclusion needs to contain the code symbol name you plan to edit, the file where the symbol is located, and the symbol code range (complete code range of the symbol not only the edit part).

If you failed to make a plan, return the conclusion in the following format:
### Thought: 
I tried my best to make a edit plan to solve the issue, but failed. I'm not sure ... 
### Result: failed

TIPS:
You need to keep collecting edit code location until all code which need be edit are collected.
Since the test file cannot be edited, it is forbidden to add the code of the test file to the edit code queue. 
You must provide the complete absolute path of the file where the code symbol should be edited that is located and complete symbol range. Provide complete code range of the symbol which shoulb be edit not only the edit part!
In the code queue, each code must be a separate line with * on head.

The most important:
HowtoEdit should be as specific and detailed as possible, without ambiguity, and patches can be generated directly from it.
Do not include code symbols that do not need to be edited in your plan! 
Make sure you include all necessary editing symbols in your conclusion! Make sure you include all necessary editing symbols in your conclusion! Make sure you include all necessary editing symbols in your conclusion! 
""" 
                    

    def run(self, project_path, issue, trajectory, related_code):
        start_time = time.time()
        plan_result = None
        final_planner_answer_list = []

        messages_list = []
        cost_tokens = 0
        prompt_tokens = 0
        completion_tokens = 0
        cost_time = 0
        for index, model in enumerate(self.model_list):
            temperature = 0
            if index == 0:
                temperature = 0.0
            else: 
                temperature = 0.8
            self.messages = []

            # assert "claude" in model
            system_message = {"role": "system", "content":self.init_prompt}
            self.messages.append(system_message)
            user_prompt = f"[Project root path]:\n{project_path}\n\n[Problem statement]: We're currently solving the following issue within our project. Here's the issue text:\n{issue}\n"                
            if related_code:
                user_prompt += "\nThe suspicious symbol for the issue is as follows:\n" + related_code + "\nThe above code symbols may not contain all the symbols which should be edited. Please browse the code further to generate a complete editing plan.\n"
            user_message = {"role": "user", "content": user_prompt}
            self.messages.append(user_message)
            
            turn = 0
            code_snippets = None
            while(turn < self.max_turn):
                turn += 1

                planner_answer_list, finish_reason_list, usage = get_llm_response(model, self.messages, temperature)
                planner_answer = planner_answer_list[0]
                finish_reason = finish_reason_list[0]
                cost_tokens += usage['total_tokens']
                prompt_tokens += usage["prompt_tokens"]
                completion_tokens += usage["completion_tokens"]
            
                # 将模型回答加入记忆
                self.messages.append(planner_answer)
                planner_answer_content = planner_answer["content"]
                if planner_answer_content is None:
                    planner_answer_content = ""
                print('planner answer-\n', json.dumps(planner_answer, indent=4))
                # 查找是否有result
                system_res = ''
                plan_result, code_snippets = extract_edit_codes(planner_answer_content)
                
                system_res_messages = []
                # 如果包含规划失败的结果，检索片段清空，开启下一轮查找
                if plan_result == RESULT.FAILED:
                    print("PLAN ERROR! Fail to make code edition plan! ")
                    code_snippets = None
                    break

                if code_snippets == None: # 没有相关修改代码片段
                    if finish_reason == "tool_calls":
                        system_res_messages += parse_tool_response(planner_answer, finish_reason, self.sandbox_session)
                        if TIME_OUT_LABEL in str(system_res_messages):
                            self.sandbox_session =  self.sandbox.get_session()
                    else:
                        print(f"finish_reason: {finish_reason}")
                        system_res = """
Error! No valid plan Found. Return your plan in following format:
### Thought: 
I have completed the formulation of the code editing plan. I promise that I have included all necessary editing code symbols in my conclusion. The code symbols that need to be edited and their editing methods are as follows:
* symbol_1 /abs/path/to/fileA 8~18:
    - HowtoEdit: edit description ...

* symbol_2 /abs/path/to/fileB 700~713:
    - HowtoEdit: edit description ...

* symbol_3 /abs/path/to/fileC 10~32:
    - HowtoEdit: edit description ...

### Result: succeed
"""                     
                else:
#                     # 成功生成了plan，进行采样和投票
#                     # 退出一个message
#                     history_messages = self.messages[:-1] 
#                     init_answer = self.messages[-1]["content"]
#                     # 这里的-1是上一次的time remainder
#                     outcome_prompt = f"""It looks like you have collected enough context to formulate code editing plan, so now generate the code editing plan. Return your plan in following format:
# ### Thought: 
# I have completed the formulation of the code editing plan. I promise that I have included all necessary editing code symbols in my conclusion. The code symbols that need to be edited and their editing methods are as follows:
# * symbol_1 /abs/path/to/fileA 8~18:
#     - HowtoEdit: edit description ...

# * symbol_2 /abs/path/to/fileB 700~713:
#     - HowtoEdit: edit description ...

# * symbol_3 /abs/path/to/fileC 10~32:
#     - HowtoEdit: edit description ...

# ### Result: succeed 
# """ 
                    
#                     history_messages[-1]["content"] = outcome_prompt + "\n\n" + history_messages[-1]["content"]

#                     sampled_planner_answer_list = []
#                     sampled_planner_answer_list.append(init_answer)
#                     # 加上原始的，共生成5个plan
#                     for _ in range(4):
#                         planner_answer_list_x, _, usage = get_llm_response(model, history_messages, 0.8)
#                         print("claude-37-sonnet -\n", planner_answer_list_x[0]["content"])
#                         sampled_planner_answer_list.append(planner_answer_list_x[0]["content"])
                    
#                     for planner_answer in sampled_planner_answer_list:
#                         plan_result, code_snippets = extract_edit_codes(planner_answer)
#                         if plan_result == RESULT.FAILED or code_snippets == None:
#                             continue
#                         else:
#                             final_planner_answer_list.append(planner_answer)
#                             self.messages.append({"role": "assistant", "content": planner_answer})
#                             messages_list.append(self.messages)
#                             self.messages.pop()
                    break

                system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
                reminder_json = {
                        "role": "user",
                        "content": system_res
                }
                system_res_messages.append(reminder_json)
                print("system response-\n", json.dumps(system_res_messages, indent=4))
                self.messages += system_res_messages
        
        # # 投票选择一个plan结果
        # selected_plan, plan_index = vote_plan(issue, final_planner_answer_list, related_code)
        
        # 非采样
        selected_plan = self.messages[-1]["content"]

        if selected_plan == None:
            plan_result = RESULT.FAILED
            code_snippets = None
            end_time = time.time()
            cost_time = end_time - start_time
            trajectory.append({
                'agent': "edit_planner",
                'cost_time': cost_time,
                'cost_tokens': cost_tokens,
                'prompt_tokens': prompt_tokens,
                'completion_tokens': completion_tokens,
            })
            return plan_result, code_snippets

        plan_result, code_snippets = extract_edit_codes(selected_plan)

        # # 去掉initial prompt
        # messages_list[plan_index].pop(0)
        # append_trajectory(trajectory, messages_list[plan_index], 'edit_planner')
        self.messages.pop(0)
        append_trajectory(trajectory, self.messages, 'edit_planner')
            
        end_time = time.time()
        cost_time = end_time - start_time
        trajectory.append({
            'agent': "edit_planner",
            'cost_time': cost_time,
            'cost_tokens': cost_tokens,
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
        })

        return plan_result, code_snippets
            


def vote_plan(issue, plan_candidates, related_code,  sample = 10):
    number = 0
    candidate_plan_str = ""
    for plan in plan_candidates:
        candidate_plan_str += f"\n[Plan {number}]: \n{plan}\n"
        candidate_plan_str += "=" * 100
        number += 1

    # 调用模型找出最优Plan
    system_prompt = """
You are a professional software engineer with expertise in resolving software issues.
Your colleagues have proposed their edit plan to solve the same software engineering issue. 
Your task is to analyze the issue and their plans, to select the *ONE* that is most likely to solve the issue from these plans.
You should return your answer as following format:
### Explanation: According to the issue description and candidate plans, .... 
### Result: Plan X

If you think that all the editing plans cannot solve the issue, You should return your answer as following format:
### Explanation: According to the issue description and candidate plans, I believe all plans can not solve the issue ...
### Result: None

NOTE!!!
You have to give me the final answer based on your thinking directly, instead of trying to keep calling tools to see more context!
"""
    user_prompt = f"""
[ISSUE DESCRIPTION]
{issue}

[RELATED CODE]
{related_code}

[CANDIDATE PLANS]
{candidate_plan_str}

[RESPONSE]
"""
    system_message = {"role": "system", "content": system_prompt}
    user_message = {"role": "user", "content": user_prompt}
    messages = [system_message, user_message]
    print("plan voting prompt - \n", user_prompt)
    response_list = []

    for i in range(0, int(sample)):
        # planner_answer, _, _ = get_llm_response("anthropic/claude-3.7-sonnet:beta", messages, 0.0)
        planner_answer, _, _ = get_llm_response("aws_sdk_claude37_sonnet", messages, 0.0)
        response_list.append(planner_answer[0]["content"])
        print("="*100)
        print(planner_answer[0])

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
