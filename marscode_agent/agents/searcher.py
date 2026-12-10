from agents.agent import MarsCodeAgent
from utils.agent_util import extract_commands, extract_codes, append_trajectory, extract_thought_codes
from utils.fence import BASH_FENCE
# from utils.llm_openrouter import get_llm_response, parse_tool_response
from utils.llm_devgpt import get_llm_response, parse_tool_response
from utils.agent_util import PLAN, TIME_OUT_LABEL, RESULT
from agents.tools_config import Tools
import time
from itertools import groupby
import json
from utils.beautiful_print import border_print


def merge_snippets(snippet_list):
    # 按文件路径和开始行顺序排列
    sorted_snippets = sorted(snippet_list, key=lambda x: (x['file_path'], x['start_line']))

    merged_snippets = []
    for file_path, group in groupby(sorted_snippets, key=lambda x: x['file_path']):
        if ("/test/" in file_path 
            or "/tests/" in file_path 
            or "/testing/" in file_path
            or "/test_" in file_path 
            or "/tox.ini" in file_path):
            continue
        
        group = list(group)  # 将group转化为列表
        
        # 合并片段逻辑
        current_merged = group[0]
        for snippet in group[1:]:
            # 如果当前片段的终止行和下一个片段的起始行相连或者重叠，就把两个片段合并起来
            if snippet['start_line'] <= current_merged['end_line'] + 10:
                current_merged['end_line'] = max(current_merged['end_line'], snippet['end_line'])
            else:
                merged_snippets.append(current_merged)
                current_merged = snippet
        
        merged_snippets.append(current_merged)
    return merged_snippets

def screen_snippets(snippet_list, lines_limit =1000):
    snippets_without_test = []
    for snippet in snippet_list:
        if ("/test/" in snippet["file_path"] 
            or "/tests/" in snippet["file_path"]  
            or "/testing/" in snippet["file_path"] 
            or "/test_" in snippet["file_path"]  
            or "/tox.ini" in snippet["file_path"] ):
            continue
        else:
            snippets_without_test.append(snippet)
    
    current_lines = 0
    final_snippets = []
    for snippet in snippets_without_test:
        if (snippet["end_line"] - snippet["start_line"] < lines_limit * 2):
            final_snippets.append(snippet)
            current_lines += snippet["end_line"] - snippet["start_line"]
        if current_lines > lines_limit:
            break
    return final_snippets

class Searcher(MarsCodeAgent):
    def __init__(self, sandbox):
        # self.model_list = ["anthropic/claude-3.7-sonnet:beta"]
        # self.model_list = ["aws_sdk_claude37_sonnet"]
        self.model_list = ["gemini-25-pro"]
        # self.model_list = ["aws_claude35_sdk_sonnet_v2"]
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
        self.init_prompt = f"""\
Act as a software code symbols searcher. You need to do your best to retrieve the suspicious code symbols (locate fault) to solve the current issue in the project:

Code symbols include class, funtion and top-level variable.

If you have completed the search for all suspicious code symbols, please return the conclusion in the following format:
### Thought: 
I have retrieved all the code symbols which is suspicious to current issue. The suspicious symbols queue sorted by suspiciousness from top to bottom is following:
* Symbol_1 /abs/path/to/fileA 11~80
* Symbol_2 /abs/path/to/fileB 500~703
* Symbol_3 /abs/path/to/fileC 10~12
### Result: succeed

Each element in the queue needs to contain a symbol's name (class name, function name, or top level variable name), the file where it is located, and the complete code range defining the symbol.
The suspicious symbols queue arranged from front to back according to the likelihood of needing to be edited (suspicion level) to solve the current problem. 
The most suspicious code symbols should be at the front of the queue.

If you don't find any suspicious code symbols (can not locate fault) or not sure, please return the conclusion in the following format:
### Thought: 
I tried my best to locate the related code which can fix the issue, but failed. I'm not sure ... 
### Result: failed

TIPS:
You need to keep collecting code symbols until all suspicious code symbols are collected.
You don't need to think about how to edit the code, your colleagues will edit the suspicious code symbols you find.
Since the test file cannot be edited, it is forbidden to add the code of the test file to the suspicious symbols queue. 
Each code symbols you provide should be a complete class, function or top level variable name. 
You must provide the complete absolute path of the file where the code symbol is located and complete range.
In the code symbols queue, each code symbol must be a separate line with * on head.
Your results should include the symbol name, the files, starting and ending lines of all suspicious code symbols.
The scope of a single code symbol should be within 500 lines. Symbols exceeding this scope should be split into more fine-grained code symbols!
""" 
    
    def run(self, project_path, issue, trajectory):
        code = ''
        cost_tokens = 0
        prompt_tokens = 0
        completion_tokens = 0
        cost_time = 0
        start_time = time.time()
        search_result = None
        # 查看一下docker cp过去的python目录是否可用
        # sandbox_res =  self.sandbox_session.execute("which python3")
        # print(sandbox_res)
        # sandbox_res =  self.sandbox_session.execute("/home/swe-bench/conda_envs/py312/bin/python3 --version")
        # print(sandbox_res)
        for model in self.model_list:
            self.messages = []
            # assert "claude" in model
            system_message = {"role": "system", "content": self.init_prompt}
            self.messages.append(system_message)
            user_message = {"role": "user", "content": f"[Project root path]:\n{project_path}\n\n[Problem statement]: We're currently solving the following issue within our project. Here's the issue text:\n{issue}\n"}
            self.messages.append(user_message)

            turn = 0
            self.code_snippets = []
            code_snippets = None
            while(turn < self.max_turn):
                turn += 1
                searcher_answer_list, finish_reason_list, usage = get_llm_response(model, self.messages)
                searcher_answer = searcher_answer_list[0]
                finish_reason = finish_reason_list[0]
                cost_tokens += usage["total_tokens"]
                prompt_tokens += usage["prompt_tokens"]
                completion_tokens += usage["completion_tokens"]
                self.messages.append(searcher_answer)
                try:
                    print(json.dumps(searcher_answer, indent=4))
                except:
                    print("Some strange characters are not displayed.")
                print(searcher_answer)
                searcher_answer_content = searcher_answer["content"]
                if searcher_answer_content is None:
                    searcher_answer_content = ""
            
                # print('searcher answer-\n', searcher_answer_content)
                # 查找是否有result
                search_result, code_snippets = extract_thought_codes(searcher_answer_content)
                # 如果包含查找失败的结果，检索片段清空，开启下一轮查找
                if search_result == RESULT.FAILED:
                    print("SEARCH ERROR! Fail to find code symbols! ")
                    code_snippets = None
                    break
                elif search_result == RESULT.SUCCEED:
                    break
                
                system_res_messages = parse_tool_response(searcher_answer, finish_reason, self.sandbox_session)
                if TIME_OUT_LABEL in str(system_res_messages):
                    self.sandbox_session =  self.sandbox.get_session()
                reminder_json = {
                        "role": "user",
                        "content": f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the code search task."
                }
                system_res_messages.append(reminder_json)
                try:
                    print('system response-\n', json.dumps(system_res_messages, indent=4))
                except:
                    print("Some strange characters are not displayed.")
                self.messages += system_res_messages

            # 去掉initial prompt
            # self.messages.pop(0)
            append_trajectory(trajectory, self.messages, 'searcher')
            if code_snippets:
                code = ''
                screened_snippets = screen_snippets(code_snippets)
                print('Screened snippets - \n', '\n'.join(str(snippet) for snippet in screened_snippets))
                merged_snippets = merge_snippets(screened_snippets)
                print('Merged snippets - \n',  '\n'.join(str(snippet) for snippet in merged_snippets))
                if len(merged_snippets) == 0:
                    print("SEARCH ERROR! symbols list is empty after merge and screen")
                    continue
            
                for snippet in merged_snippets:
                    cmd = f'review_file -f {snippet["file_path"]} -s {snippet["start_line"]} -e {snippet["end_line"]} --line_limit'
                    code += self.sandbox_session.execute(cmd) + '\n'
                    
                # 检查结果中是否有代码
                if "【" not in code:
                    print("SEARCH ERROR! code review fail in symbols list")
                    continue
                else:
                    break

        self.sandbox_session.close()
        end_time = time.time()
        cost_time = end_time - start_time
        trajectory.append({
            'agent': "searcher",
            'cost_time': cost_time,
            'cost_tokens': cost_tokens,
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
        })
        return code, ''