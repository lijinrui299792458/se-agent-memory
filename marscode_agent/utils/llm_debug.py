import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time
import json
import subprocess
import shlex
# from utils.beautiful_print import border_print

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

def send_request(model, messages, temperature = 0.0, n = 1):
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}"
    }
    data = {
        "model": model,
        "messages": messages,
        "top_p": 1,
        "n": n,
        "temperature": temperature,
        "max_tokens": 2048,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "info",
                    "description": "Call the `info` function to get the documentation and source code for any variable, function, package, class, method reference, field reference, or dotted reference visible in the current frame.  Examples include: n, e.n where e is an expression, and t.n where t is a type. Unless it is from a common, widely-used library, you MUST call `info` exactly once on any symbol that is referenced in code leading up to the error.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "value": {
                                "type": "string",
                                "description": "The reference to get the information for."
                            }
                        },
                        "required": [ "value"  ]
                    }
                }
            },
            {
                "type": "function",
                "function":  {
                    "name": "debug",
                    "description": "Call the `debug` function to run Pdb debugger commands on the stopped program. You may call the `pdb` function to run the following commands: `bt`, `up`, `down`, `p expression`, `list`.  Call `debug` to print any variable value or expression that you believe may contribute to the error.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {
                                "type": "string",
                                "description": "The pdb command to run."
                            }
                        },
                        "required": [ "command" ]
                    }
                }
            },
            {
                "type": "function",
                "function":  {
                    "name": "slice",
                    "description": "Call the `slice` function to get the code used to produce the value currently stored a variable.  You MUST call `slice` exactly once on any variable used but not defined in the current frame's code.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "name": {
                                "type": "string",
                                "description": "The variable to look at."
                            }
                        },
                        "required": [ "name"  ]
                    }
                }
            },
        ]
        # "tool_choice": "any"
    }
    length = sum(len(str(obj)) for obj in messages)
    
    session = requests.Session()
    retry_limit = 3
    current_retry = 0
    while True:
        retry = Retry(
            total=15, 
            backoff_factor=2,  
            status_forcelist=tuple(range(401, 6000)),  
            allowed_methods=["POST"] 
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        chat_url = "https://openrouter.ai/api/v1/chat/completions"

        response = session.post(url=chat_url, headers=headers, json=data, timeout=(120, 120))
        resp_json = response.json()
        print(json.dumps(resp_json, indent=4))
        if response.status_code != 200 or "error" in resp_json["choices"][0]:
            # print("response.status_code: ", response.status_code)
            if length > 200000:
                raise Exception(f"Token limit protect! Message length: {length}\n{resp_json}")
            time.sleep(30) #防止tpm被打满
            current_retry += 1
            if current_retry >= retry_limit:
                break
            else:
                continue
        return resp_json

    raise Exception(f"Failed to get response from LLM, Message length: {length}\n{resp_json}")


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
    print("choice length: ", len(assistant_response["choices"]))
    for choice in assistant_response["choices"]:
        decoded_answer.append(choice["message"])
        finish_reason.append(choice["finish_reason"])
    return decoded_answer, finish_reason, assistant_response["usage"]
        

def parse_tool_response(anwser, finish_reason, sandbox_session):
    result = []
    if finish_reason == "tool_calls":
        tool_call_length = len(anwser["tool_calls"])
        print(f"tool_call_length: {tool_call_length}")
        for tool_call in anwser["tool_calls"]:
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
            if status == "Tool Call Status: -1":
                tool_message.update({"is_error": True})
            result.append(tool_message)
    return result

if __name__ == "__main__":
    model = "anthropic/claude-3.5-sonnet:beta"
    model = "openai/gpt-4o-2024-11-20"
    model = "deepseek/deepseek-chat"
    model = "qwen/qwen-2.5-coder-32b-instruct"
    model = "deepseek/deepseek-r1"
    system_prompt = 'You are a debugging assistant. You will be given a stack trace for \nan error and answer questions related to the root cause of the \nerror.\n\nCall the `debug` function to run Pdb debugger commands on the stopped program. You may call the `pdb` function to run the following commands: `bt`, `up`, `down`, `p expression`, `list`.  Call `debug` to print any variable value or expression that you believe may contribute to the error.\n\nCall the `info` function to get the documentation and source code for any variable, function, package, class, method reference, field reference, or dotted reference visible in the current frame.  Examples include: n, e.n where e is an expression, and t.n where t is a type. Unless it is from a common, widely-used library, you MUST call `info` exactly once on any symbol that is referenced in code leading up to the error.\n\nCall any provided functions as many times as you would like.\n\nThe root cause of any error is likely due to a problem in the source\ncode from the user.  \n\nExplain why each variable contributing to the error has been set \nto the value that it has.\n\nContinue with your explanations until you reach the root cause of \nthe error. Your answer may be as long as necessary.\n\nEnd your answer with a section titled "##### Recommendation\\\\n" that\ncontains one of:\n* a fix if you have identified the root cause\n* a numbered list of 1-3 suggestions for how to continue debugging if\n  you have not\n'
    # user_message = {'role': 'user', 'content': "The program has this stack trace:\n```\n    [... skipping 4 hidden frame(s)]\n\n> /path/to/project/test/swe-lite/test_sympy__sympy-17655.py(9)<module>()\n      1 from sympy import geometry as ge\n      2 import sympy\n      3 \n      4 point1 = ge.Point(0,0)\n      5 point2 = ge.Point(1,1)\n      6 \n      7 print(point1 + point2 * sympy.sympify(2.0)) # This line works\n      8 \n----> 9 print(point1 + sympy.sympify(2.0) * point2) # This line should raise an exception\n\n    Global variables:\n      point1: Point2D = Point2D(0, 0)\n      point2: Point2D = Point2D(1, 1)\n\n    [... skipping 1 hidden frame(s)]\n\n\n```\n\nThe program encountered the following error:\n```\nsympy.geometry.exceptions.GeometryError: Don't know how to add 2.0*Point2D(1, 1) and a Point object\n```\n\nThis was the command line:\n```\n/path/to/project/test/swe-lite/test_sympy__sympy-17655.py\n```\n\nwhy"}
   
    user_prompt = "The program has this stack trace:\n```\n    [... skipping 4 hidden frame(s)]\n\n> /path/to/project/test/swe-lite/test_sympy__sympy-17655.py(9)<module>()\n      1 from sympy import geometry as ge\n      2 import sympy\n      3 \n      4 point1 = ge.Point(0,0)\n      5 point2 = ge.Point(1,1)\n      6 \n      7 print(point1 + point2 * sympy.sympify(2.0)) # This line works\n      8 \n----> 9 print(point1 + sympy.sympify(2.0) * point2) # This line should raise an exception\n\n    Global variables:\n      point1: Point2D = Point2D(0, 0)\n      point2: Point2D = Point2D(1, 1)\n\n    [... skipping 1 hidden frame(s)]\n\n\n```\n\nThe program encountered the following error:\n```\nsympy.geometry.exceptions.GeometryError: Don't know how to add 2.0*Point2D(1, 1) and a Point object\n```\n\nThis was the command line:\n```\n/path/to/project/test/swe-lite/test_sympy__sympy-17655.py\n```\n\nwhy"
    # user_prompt = "I wish to view the contents of the files /tmp/a.py and /tmp/b.py simultaneously."
    messages = [{"role": "user", "content": system_prompt + "\n\n" + user_prompt}]
    answer_list, finish_reason_list, usage = get_llm_response(model, messages)
    print(json.dumps(answer_list, indent=4))
    messages.append(answer_list[0])
    tool_call_id = answer_list[0]["tool_calls"][0]["id"]
    # print(tool_call_id)
    # tool_message = {
    #     "role": "tool",
    #     "name": "str_replace_editor",
    #     "tool_call_id": tool_call_id,
    #     # "tool_call_id": "toolu_01M6AVSoMWoMqT6aC3ee4qNN",
    #     "content": "The content is empty.",
    # }
    # messages.append(tool_message)
    # messages.append({"role":"user", "content": "Why don't you have a suggestion that gives me two tool_calls at once?"})
    # searcher_answer_list, finish_reason_list, usage = get_llm_response(model, messages)
    # print(searcher_answer_list)

    