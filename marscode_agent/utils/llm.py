import re
import os
import json
import requests
from typing import Any, Dict, List, Mapping, Optional, ClassVar, Callable, Tuple
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time

config_file_path = os.path.join(os.path.dirname(__file__), "..", "config.json")
with open(config_file_path, 'r') as config_file:
    config = json.load(config_file)

def get_jwt_token():
    jwt_url = 'https://cloud.example.com/auth/api/v1/jwt'
    secret = config.get('byte_cloud_secret', None)
    #print(secret)
    headers = {'Authorization': f'Bearer {secret}'}
    response = requests.get(jwt_url, headers=headers)
    return response.headers["X-Jwt-Token"]

def get_extra_header():
    token = get_jwt_token()
    headers = {"X-JWT-TOKEN": token}
    return headers

def send_request(model, messages, temperature = 0.0, n = 1):
    data = {}
    request_args = {
        'disable_antidirt': True,
        'model': model,
        'request_timeout': None,
        'max_tokens': 2048,
        'stream': False,
        'n': n,
        'temperature': temperature,
        'top_p': 1,
        'api_key': None,
        'api_base': None,
        'organization': None
    }
    data["messages"] = messages
    length = sum(len(str(obj)) for obj in messages)
    data.update(request_args)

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

        chat_url = "https://devgpt.example.com/v1/chat"

        response = session.post(chat_url, json=data, headers=get_extra_header(), timeout=(120, 120))
        resp_json = response.json()

        if resp_json["code"] != 0 or response.status_code != 200:
            print("response.status_code: ", response.status_code)
            if length > 200000:
                raise Exception(f"Token limit protect! Message length: {length}\n{resp_json}")
            time.sleep(30) #防止tpm被打满
            current_retry += 1
            if current_retry >= retry_limit:
                break
            else:
                continue
            
        resp_json = response.json()
        return resp_json["data"]

    raise Exception(f"Failed to get response from LLM, Message length: {length}\n{resp_json}")



def get_llm_response(model: str, messages, temperature = 0.0, n = 1):
    decoded_answer = []
    if model == "gpt-3.5":
        assistant_response = send_request("gpt-35-turbo-16k", messages, temperature, n)
        # decoded_answer = assistant_response["choices"][0]["message"]["content"]
    elif model == "gpt-4-32k-0613":
        assistant_response = send_request("gpt-4-32k-0613", messages, temperature, n)
        # decoded_answer = assistant_response["choices"][0]["message"]["content"]
    elif model == "aws_claude35_sonnet":
        assistant_response = send_request("aws_claude35_sonnet", messages, temperature, n)
        # assistant_response = get_claude_response(messages)  
        # return [assistant_response], {'total_tokens': 0}
        # decoded_answer = assistant_response["choices"][0]["message"]["content"]
    elif model == "aws_claude35_sdk_sonnet_v2":
        assistant_response = send_request("aws_claude35_sdk_sonnet_v2", messages, temperature, n)
    else:
        assistant_response = send_request("gpt-4o-2024-05-13", messages, temperature, n)
        # decoded_answer = assistant_response["choices"][0]["message"]["content"]
    
    for choice in assistant_response["choices"]:
        decoded_answer.append(choice["message"]["content"])
    return decoded_answer, assistant_response["usage"]




