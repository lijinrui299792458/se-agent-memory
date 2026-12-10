from agents.agent import MarsCodeAgent
from utils.agent_util import extract_result, append_trajectory
# from utils.llm_openrouter import get_llm_response, parse_tool_response
from utils.llm_devgpt import get_llm_response, parse_tool_response
from utils.agent_util import TIME_OUT_LABEL
import time
import json
from utils.beautiful_print import border_print

NEED_RESET = True
class SymbolProgrammer(MarsCodeAgent):
    def __init__(self,sandbox):
        # self.model = "anthropic/claude-3.7-sonnet:beta"
        self.model = "aws_sdk_claude37_sonnet"
        self.max_turn = 20
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.patches_number = 5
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
    
    def build_init_prompt(self):
        init_prompt = f"""\
Act as an code owner. Follow the user's Edit Instructions to edit the user given code. Always use best practices when coding. Respect and use existing conventions, libraries, etc that are already present in the code base.

You will be responsible for a section of code. Do your best to understand the user given code from the owner's perspective and follow the Edit Instructions to edit the user given code.

WORK PROCESS: Your process for solving the problem is: Fully understand the code you are responsible for and the Edit Instructions -> Read more code to get enough context  -> Follow the Edit Instructions to edit the given code. -> Provide final report if you have complete the Edit Instruction.

The command line you generate will be run in the bash sandbox environment, and the running results will be returned to you through the system messages.

Once you want to modify the code you MUST: 
        * Include *ALL* the code being searched and replaced!
        * If the code patch you provide is successfully applied, the differences before and after the code modification will be returned.
        * The paths of modified files must be completely absolute paths.
        * Make sure the patch you provide is indented correctly especially in python programs: The indentation of old lines is exactly the same as the original code, and the indentation of new lines is correct.
        * All patches must be based on the original code viewed by the tools, and fabricated code patch(es) is prohibited.
        * Previously successfully applied patches will modify the code, and new patches must be applied based on the current code. Please review the relevant code again then provide new patches.
        * The old line(s) can not be empty! The old lines must be the code in the snippet you are responsible for, and must be exactly the same!

FINAL REPORT: If you have confirmed that you have completed the Edit Instructions, You should return your answer as following format:
### Explanation: I have successfully complete the Edit Instructions by ...
### Result: succeed

IMPORTANT TIPS: 
        * Please submit the first command first, then after receiving the response, you can issue the second command. You are free to use any other bash communication.
        * You need to do your best to complete the Edit Instructions and comply with grammatical standards.
"""
        return init_prompt

    def run(self, project_path, issue, trajectory, instance_id ,responsible_code, edit_method, symbol_index, edit_limit = True, approved_patches = None):
        cost_tokens = 0
        prompt_tokens = 0
        completion_tokens = 0
        cost_time = 0
        start_time = time.time()
        
        self.messages = []
        self.init_prompt = ''
        self.init_prompt = self.build_init_prompt()
    
        # assert "claude" in self.model
        system_message = {"role": "system", "content": self.init_prompt}
        self.messages.append(system_message)
        user_prompt = f"[Project root path]:\n{project_path}\n\n[Edit Instructions]: {edit_method}\n[User Given Code]:\n{responsible_code}\n"
        self.messages.append({"role": "user", "content": user_prompt})

        turn = 0
        final_answer = ''
        final_patch = ''
        result = None

        cost_tokens = 0
        cost_time_generate = 0
        cost_time_p2p = 0
        edit_record = ''
        while(turn < self.max_turn):
            turn += 1            
            symbol_programmer_answer_list, finish_reason_list, usage = get_llm_response(self.model, self.messages)
            symbol_programmer_answer = symbol_programmer_answer_list[0]
            finish_reason = finish_reason_list[0]
            cost_tokens += usage['total_tokens']
            prompt_tokens += usage["prompt_tokens"]
            completion_tokens += usage["completion_tokens"]
            
            # 将模型回答加入记忆
            self.messages.append(symbol_programmer_answer)
            symbol_programmer_answer_content = symbol_programmer_answer["content"]
            if symbol_programmer_answer_content is None:
                symbol_programmer_answer_content = ""
            print('symbol programmer answer-\n', json.dumps(symbol_programmer_answer, indent=4))
            system_res = ''
            
            result = extract_result(symbol_programmer_answer_content)
            system_res_messages = []
            if result != None:
                final_answer = symbol_programmer_answer_content
                original_patch = self.sandbox.get_diff_result(project_path)
                if original_patch.strip() == '':
                    system_res = "ERROR! Your do not make any valid edit and can not report!"
                else:
                    final_answer = symbol_programmer_answer_content
                    final_patch = original_patch
                    break
            else:
                system_res_messages += parse_tool_response(symbol_programmer_answer, finish_reason, self.sandbox_session)
                if TIME_OUT_LABEL in str(system_res_messages):
                    self.sandbox_session =  self.sandbox.get_session()
            system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
            reminder_json = {
                    "role": "user",
                    "content": system_res
            }
            system_res_messages.append(reminder_json)
            print("system response-\n", json.dumps(system_res_messages, indent=4))
            self.messages += system_res_messages

        # 去掉initial prompt
        # self.messages.pop(0)
        append_trajectory(trajectory, self.messages, f'symbol_editor_{symbol_index}')
        #trajectory.append({'agent': "symbol_programmer", 'cost_time_generate': cost_time_generate, 'cost_time_p2p': cost_time_p2p,'cost_time': cost_time_generate + cost_time_p2p, 'cost_tokens': cost_tokens})
        end_time = time.time()
        cost_time = end_time - start_time
        trajectory.append({
            'agent': f'symbol_editor_{symbol_index}',
            'cost_time': cost_time,
            'cost_tokens': cost_tokens,
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
        })
        return final_answer, final_patch