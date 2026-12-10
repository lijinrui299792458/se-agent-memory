import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time
import json
import subprocess
import shlex
from utils.beautiful_print import border_print
from openai import OpenAI

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
client = OpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key=OPENROUTER_API_KEY,
)
def send_request(model, messages, temperature = 0.0, n = 1):
    print("messages -")
    print(json.dumps(messages, indent=4))
    completion = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "str_replace_editor",
                    "description": """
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
""",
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
                    "description": """
Run commands in a bash shell
* When invoking this tool, the contents of the "command" parameter does NOT need to be XML-escaped.
* You have access to a mirror of common linux and python packages via apt and pip.
* State is persistent across command calls and discussions with the user.
* To inspect a particular line range of a file, e.g. lines 10-25, try 'sed -n 10,25p /path/to/the/file'.
* Please avoid commands that may produce a very large amount of output.
* Please run long lived commands in the background, e.g. 'sleep 10 &' or start a server in the background.
""",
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
            },
            {
                "type": "function",
                "function": {
                    "name": "ckg_tool",
                    "description": """
The tool includes a total of 6 commands. The usage requirements and application scenarios for each command are as follows:
* `search_class_in_project`: Search the implementation location of a class within the project scope. The parameter `class_name` is necessary to specify the class to be searched, while the parameter `project_path` is always the root directory of the current project which is required to limit the search scope.
* `search_function_in_project`: Similar with `search_class_in_project`, but to search the implementation location of a function instead of a class. The parameter `function_name` is necessary to specify the function to be searched, while the parameter `project_path` plays the same role as in the command `search_class_in_project`.
* `search_file_in_project`: Search the absolute path for a given file name within the project scope. The parameter `file_name` is necessary to specify the name of the file to be searched, while the parameter `project_path` plays the same role as in the command `search_class_in_project`.
* `search_identifier_in_file`: Search where an identifier occurs in the file. The parameter `identifier` is necessary to specify the identifier to be searched, while the parameter `file_path` gives an absolute file path, which is required to limit the search scope within the file.
* `view_definition`: View the definition according to identifier name and position. This function simulates the 'Go to Definition' feature in an IDE. The parameters `file_path`, `lineno`, and `identifier` specify the file path, the line number in the code, and the identifier name of the called element, respectively. Together, they indicate where the call occurs, and then this command searches and returns the location where the called identifier is declared. The parameter `project_path` is always the root directory of the current project which is required to limit the search scope.
* `view_references`: View the code snippets that reference the identifier in the project. This function simulates the 'Find References' feature in an IDE. The usage of parameters is similar to the command `view_definition`, but the current command returns all positions where the specified identifier is called within the project.
""",
                    "parameters": {
                        "properties": {
                            "command": {
                                "description": "The commands to run. Allowed options are: `search_class_in_project`, `search_function_in_project`, `search_file_in_project`, `search_identifier_in_file`, `view_definition`, `view_references`.",
                                "enum": ["search_class_in_project", "search_function_in_project", "search_file_in_project", "search_identifier_in_file", "view_definition", "view_references"],
                                "type": "string",
                            },
                            "class_name": {
                                "description": "Required parameter of `search_class_in_project` command, which is used to specify the name of the class to be searched. For example, a class name 'BuildPy', etc.",
                                "type": "integer",
                            },
                            "function_name": {
                                "description": "Required parameter of `search_function_in_project` command, which is used to specify the name of the function to be searched. For example, a function name 'update_matplotlibrc', etc.",
                                "type": "string",
                            },
                            "file_name": {
                                "description": "Required parameter of `search_file_in_project` command, which is used to specify the name of the file (with suffix) to be searched. For example, a file name 'setup.py', etc.",
                                "type": "string",
                            },
                            "project_path": {
                                "description": "Absolute path to the root directory of the current project, which is used to limit the search scope, required in all commands except `search_identifier_in_file`. For example, '/opt/django__django', '/home/swe-bench/matplotlib__matplotlib', etc.",
                                "type": "string",
                            },
                            "file_path": {
                                "description": "To specify the absolute path of a file. Required parameter of `search_identifier_in_file`, `view_definition` and `view_references` commands. For `search_identifier_in_file` command, it is used to limit the search scope within the specified file. While for `view_definition` and `view_references` commands, it is used together with another parameter `lineno` to determine the location of the specified identifier.",
                                "type": "string",
                            },
                            "lineno": {
                                "description": "Required parameter of `view_definition` and `view_references` commands, which is used together with another parameter `file_path` to determine the location of the specified identifier.",
                                "type": "integer",
                            },
                            "identifier": {
                                "description": "Required parameter for the `search_identifier_in_file`, `view_definition`, and `view_references` commands, which is used to specify the identifier to be searched, viewed for definitions, and viewed for references, respectively.",
                                "type": "string",
                            }
                        },
                        "required": ["command"],
                        "type": "object",
                    }
                }
            },
        ],
    )
    resp_json = json.loads(completion.model_dump_json()) 
    return resp_json


# def send_request(model, messages, temperature = 0.0, n = 1):
#     headers = {
#         "Authorization": f"Bearer {OPENROUTER_API_KEY}"
#     }
#     data = {
#         "model": model,
#         "messages": messages,
#         'provider': {
#             'order': [
#                 'Google'
#             ]
#         },
#         "top_p": 1,
#         "n": n,
#         "temperature": temperature,
#         "max_tokens": 2048,
#         "tools": 
#         [
#             {
#                 "type": "function",
#                 "function": {
#                     "name": "str_replace_editor",
#                     "description": """
# Custom editing tool for viewing, creating and editing files
# * State is persistent across command calls and discussions with the user
# * If `path` is a file, `view` displays the result of applying `cat -n`. If `path` is a directory, `view` lists non-hidden files and directories up to 2 levels deep
# * The `create` command cannot be used if the specified `path` already exists as a file !!! If you know that the `path` already exists, please remove it first and then perform the `create` operation!
# * If a `command` generates a long output, it will be truncated and marked with `<response clipped>`
# * The `undo_edit` command will revert the last edit made to the file at `path`

# Notes for using the `str_replace` command:
# * The `old_str` parameter should match EXACTLY one or more consecutive lines from the original file. Be mindful of whitespaces!
# * If the `old_str` parameter is not unique in the file, the replacement will not be performed. Make sure to include enough context in `old_str` to make it unique
# * The `new_str` parameter should contain the edited lines that should replace the `old_str`
# """,
#                     "parameters": {
#                         "properties": {
#                             "command": {
#                                 "description": "The commands to run. Allowed options are: `view`, `create`, `str_replace`, `insert`, `undo_edit`.",
#                                 "enum": ["view", "create", "str_replace", "insert", "undo_edit"],
#                                 "type": "string",
#                             },
#                             "file_text": {
#                                 "description": "Required parameter of `create` command, with the content of the file to be created.",
#                                 "type": "string",
#                             },
#                             "insert_line": {
#                                 "description": "Required parameter of `insert` command. The `new_str` will be inserted AFTER the line `insert_line` of `path`.",
#                                 "type": "integer",
#                             },
#                             "new_str": {
#                                 "description": "Optional parameter of `str_replace` command containing the new string (if not given, no string will be added). Required parameter of `insert` command containing the string to insert.",
#                                 "type": "string",
#                             },
#                             "old_str": {
#                                 "description": "Required parameter of `str_replace` command containing the string in `path` to replace.",
#                                 "type": "string",
#                             },
#                             "path": {
#                                 "description": "Absolute path to file or directory, e.g. `/repo/file.py` or `/repo`.",
#                                 "type": "string",
#                             },
#                             "view_range": {
#                                 "description": "Optional parameter of `view` command when `path` points to a file. If none is given, the full file is shown. If provided, the file will be shown in the indicated line number range, e.g. [11, 12] will show lines 11 and 12. Indexing at 1 to start. Setting `[start_line, -1]` shows all lines from `start_line` to the end of the file.",
#                                 "items": {"type": "integer"},
#                                 "type": "array",
#                             },
#                         },
#                         "required": ["command", "path"],
#                         "type": "object",
#                     }
#                 }
#             },
#             {
#                 "type": "function",
#                 "function": {
#                     "name": "bash",
#                     "description": """
# Run commands in a bash shell
# * When invoking this tool, the contents of the "command" parameter does NOT need to be XML-escaped.
# * You have access to a mirror of common linux and python packages via apt and pip.
# * State is persistent across command calls and discussions with the user.
# * To inspect a particular line range of a file, e.g. lines 10-25, try 'sed -n 10,25p /path/to/the/file'.
# * Please avoid commands that may produce a very large amount of output.
# * Please run long lived commands in the background, e.g. 'sleep 10 &' or start a server in the background.
# """,
#                     "parameters": {
#                         "properties": {
#                             "command": {
#                                 "description": "The bash command to run. Required unless the tool is being restarted.",
#                                 "type": "string",
#                             },
#                         },
#                         "type": "object",
#                     }
#                 }
#             },
#             {
#                 "type": "function",
#                 "function": {
#                     "name": "ckg_tool",
#                     "description": """
# The tool includes a total of 6 commands. The usage requirements and application scenarios for each command are as follows:
# * `search_class_in_project`: Search the implementation location of a class within the project scope. The parameter `class_name` is necessary to specify the class to be searched, while the parameter `project_path` is always the root directory of the current project which is required to limit the search scope.
# * `search_function_in_project`: Similar with `search_class_in_project`, but to search the implementation location of a function instead of a class. The parameter `function_name` is necessary to specify the function to be searched, while the parameter `project_path` plays the same role as in the command `search_class_in_project`.
# * `search_file_in_project`: Search the absolute path for a given file name within the project scope. The parameter `file_name` is necessary to specify the name of the file to be searched, while the parameter `project_path` plays the same role as in the command `search_class_in_project`.
# * `search_identifier_in_file`: Search where an identifier occurs in the file. The parameter `identifier` is necessary to specify the identifier to be searched, while the parameter `file_path` gives an absolute file path, which is required to limit the search scope within the file.
# * `view_definition`: View the definition according to identifier name and position. This function simulates the 'Go to Definition' feature in an IDE. The parameters `file_path`, `lineno`, and `identifier` specify the file path, the line number in the code, and the identifier name of the called element, respectively. Together, they indicate where the call occurs, and then this command searches and returns the location where the called identifier is declared. The parameter `project_path` is always the root directory of the current project which is required to limit the search scope.
# * `view_references`: View the code snippets that reference the identifier in the project. This function simulates the 'Find References' feature in an IDE. The usage of parameters is similar to the command `view_definition`, but the current command returns all positions where the specified identifier is called within the project.
# """,
#                     "parameters": {
#                         "properties": {
#                             "command": {
#                                 "description": "The commands to run. Allowed options are: `search_class_in_project`, `search_function_in_project`, `search_file_in_project`, `search_identifier_in_file`, `view_definition`, `view_references`.",
#                                 "enum": ["search_class_in_project", "search_function_in_project", "search_file_in_project", "search_identifier_in_file", "view_definition", "view_references"],
#                                 "type": "string",
#                             },
#                             "class_name": {
#                                 "description": "Required parameter of `search_class_in_project` command, which is used to specify the name of the class to be searched. For example, a class name 'BuildPy', etc.",
#                                 "type": "integer",
#                             },
#                             "function_name": {
#                                 "description": "Required parameter of `search_function_in_project` command, which is used to specify the name of the function to be searched. For example, a function name 'update_matplotlibrc', etc.",
#                                 "type": "string",
#                             },
#                             "file_name": {
#                                 "description": "Required parameter of `search_file_in_project` command, which is used to specify the name of the file (with suffix) to be searched. For example, a file name 'setup.py', etc.",
#                                 "type": "string",
#                             },
#                             "project_path": {
#                                 "description": "Absolute path to the root directory of the current project, which is used to limit the search scope, required in all commands except `search_identifier_in_file`. For example, '/opt/django__django', '/home/swe-bench/matplotlib__matplotlib', etc.",
#                                 "type": "string",
#                             },
#                             "file_path": {
#                                 "description": "To specify the absolute path of a file. Required parameter of `search_identifier_in_file`, `view_definition` and `view_references` commands. For `search_identifier_in_file` command, it is used to limit the search scope within the specified file. While for `view_definition` and `view_references` commands, it is used together with another parameter `lineno` to determine the location of the specified identifier.",
#                                 "type": "string",
#                             },
#                             "lineno": {
#                                 "description": "Required parameter of `view_definition` and `view_references` commands, which is used together with another parameter `file_path` to determine the location of the specified identifier.",
#                                 "type": "integer",
#                             },
#                             "identifier": {
#                                 "description": "Required parameter for the `search_identifier_in_file`, `view_definition`, and `view_references` commands, which is used to specify the identifier to be searched, viewed for definitions, and viewed for references, respectively.",
#                                 "type": "string",
#                             }
#                         },
#                         "required": ["command"],
#                         "type": "object",
#                     }
#                 }
#             },
#         ],
#         # "tool_choice": "any"
#     }
#     length = sum(len(str(obj)) for obj in messages)
    
#     session = requests.Session()
#     retry_limit = 3
#     current_retry = 0
#     while True:
#         retry = Retry(
#             total=15, 
#             backoff_factor=2,  
#             status_forcelist=tuple(range(401, 6000)),  
#             allowed_methods=["POST"] 
#         )
#         adapter = HTTPAdapter(max_retries=retry)
#         session.mount("http://", adapter)
#         session.mount("https://", adapter)

#         chat_url = "https://openrouter.ai/api/v1/chat/completions"

#         print("data - ", json.dumps(data, indent=4))
#         response = session.post(url=chat_url, headers=headers, json=data, timeout=(120, 120))
#         resp_json = response.json()
#         # print("resp_json: ", resp_json)
#         print(json.dumps(resp_json, indent=4))
#         if response.status_code != 200 or "choices" not in resp_json or "error" in resp_json["choices"][0]:
#             # print("response.status_code: ", response.status_code)
#             if length > 1000000:
#                 raise Exception(f"Token limit protect! Message length: {length}\n{resp_json}")
#             time.sleep(30) #防止tpm被打满
#             current_retry += 1
#             if current_retry >= retry_limit:
#                 break
#             else:
#                 continue
#         return resp_json

#     raise Exception(f"Failed to get response from LLM, Message length: {length}\n{resp_json}")


def process_cmd(command):
    # 执行命令并获取结果
    result = subprocess.run(command, shell=True, capture_output=True, text=True)
    # 获取返回状态码
    return_code = result.returncode
    # 获取标准输出
    output = result.stdout
    # 获取标准错误
    error = result.stderr
    return return_code, output, error


def get_llm_response(model: str, messages, temperature = 0.0, n = 1):
    decoded_answer = []
    finish_reason = []
    assistant_response = send_request(model, messages, temperature, n)
    # print(assistant_response)
    # print("choice length: ", len(assistant_response["choices"]))
    for choice in assistant_response["choices"]:
        decoded_answer.append(choice["message"])
        finish_reason.append(choice["finish_reason"])
    return decoded_answer, finish_reason, assistant_response["usage"]
        

def parse_tool_response(answer, finish_reason, sandbox_session):
    result = []
    print(f"finish_reason: {finish_reason}")
    if finish_reason == "tool_calls":
        # tool_call_length = len(answer["tool_calls"])
        # print(f"tool_call_length: {tool_call_length}")
        for tool_call in answer["tool_calls"]:
            tool_call_id = tool_call["id"]
            tool_name = tool_call["function"]["name"]
            tool_arguments = json.loads(tool_call["function"]["arguments"])
            if tool_name == "str_replace_editor":
                cmd = f"cd /home/swe-bench/tools/claude_tools/ && /home/swe-bench/conda_envs/py312/bin/python3 execute_str_replace_editor.py"
            elif tool_name == "bash":
                cmd = f"cd /home/swe-bench/tools/claude_tools/ && /home/swe-bench/conda_envs/py312/bin/python3 execute_bash.py"
            elif tool_name == "ckg_tool":
                cmd = f"cd /home/swe-bench/tools/claude_tools/ && /home/swe-bench/conda_envs/py312/bin/python3 execute_ckg_tool.py"
            else:
                tool_message = {
                    "role": "tool",
                    "name": tool_name,
                    "tool_call_id": tool_call_id,
                    "content": "The tool name you provided is not in the list. Please choose one from `str_replace_editor`, `bash`, or `ckg_tool`!",
                    "is_error": True
                }
                result.append(tool_message)
                continue
            for key in tool_arguments:
                # print(key)
                # print(tool_arguments[key])
                # 例如view_range的形式可能包含空格，例如[10, 50]，因此要加一下双引号
                if isinstance(tool_arguments[key], list):
                    try:
                        tool_arguments[key] = str([int(factor) for factor in tool_arguments[key]])
                    except:
                        pass
                elif isinstance(tool_arguments[key], int):
                    cmd += f' --{key} {tool_arguments[key]}'
                elif isinstance(tool_arguments[key], bool):
                    cmd += f' --{key} {tool_arguments[key]}'
                else:
                    cmd += f' --{key} {shlex.quote(tool_arguments[key])}'
            cmd += ' > /home/swe-bench/tools/claude_tools/log.out 2>&1'
            # print(repr(cmd))
            _ =  sandbox_session.execute(cmd)
            sandbox_res =  sandbox_session.execute("cat /home/swe-bench/tools/claude_tools/log.out")
            status = ""
            status_line_index = -1
            sandbox_res_str_list = sandbox_res.split("\n")
            for index, line in enumerate(sandbox_res_str_list):
                if line.strip().startswith("Tool Call Status:"):
                    status = line
                    status_line_index = index
                    break
            if status_line_index != -1:
                sandbox_res_str_list.pop(status_line_index)
            res_content = "\n".join(sandbox_res_str_list)  
            print(status)
            tool_message = {
                "role": "tool",
                "name": tool_name,
                "tool_call_id": tool_call_id,
                "content": res_content,
            }
            try:
                _ = json.dumps(tool_message)
            except:
                tool_message["content"] = "Some strange characters are not displayed."
            if status == "Tool Call Status: -1":
                tool_message.update({"is_error": True})
            result.append(tool_message)
    return result
