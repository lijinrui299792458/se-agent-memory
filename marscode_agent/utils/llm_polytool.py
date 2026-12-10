import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time
import json
import httpx
import random
import openai
import logging

logging.getLogger('httpx').setLevel(logging.ERROR)

config_file_path = os.path.join(os.path.dirname(__file__), "..", "config.json")
with open(config_file_path, 'r') as config_file:
    config = json.load(config_file)

from utils.cache import Cache, NullCache, HashKey
cache_name = os.environ.get("LLM_CACHE_KEY", "default")
llm_cache_chat = Cache(os.path.expanduser(f'./out/cache/chat_{cache_name}.db')) if cache_name else NullCache()

def get_jwt_token():
    jwt_url = 'https://cloud.example.com/auth/api/v1/jwt'
    secret = config.get('byte_cloud_secret')
    #print(secret)
    headers = {'Authorization': f'Bearer {secret}'}
    response = requests.get(jwt_url, headers=headers)
    return response.headers["X-Jwt-Token"]

def get_extra_header():
    token = get_jwt_token()
    headers = {"X-JWT-TOKEN": token}
    return headers

def merge_dicts(dict1, dict2):
    msgs_1 = dict1["message"]
    msgs_2 = dict2["message"]
    merged_dict = {}
    for key in set(msgs_1.keys()).union(msgs_2.keys()):
        if key in msgs_1 and msgs_1[key]:
            merged_dict[key] = msgs_1[key]
        elif key in msgs_2 and msgs_2[key]:
            merged_dict[key] = msgs_2[key]
        else:
            merged_dict[key] = msgs_2.get(key) or msgs_1.get(key)
    super_dict = dict1.copy()
    super_dict["message"] = merged_dict
    return super_dict

def merge_list_of_dicts(lst):
    combined_dict = {}
    
    for d in lst:
        index = d['index']
        if index in combined_dict:
            combined_dict[index] = merge_dicts(combined_dict[index], d)
        else:
            combined_dict[index] = d
        # devgpt有的时候返回的结果不稳定，会使得role为空，这里强制填充一下
        combined_dict[index]["message"]["role"] = "assistant"
    
    merged_list = list(combined_dict.values())
    return merged_list

def send_request_devgpt(model, messages, tools, kwargs, orch_client):
    data = {
        'disable_antidirt': True,
        'model': model,
        'request_timeout': None,
        'max_tokens': 1024 * 8,
        'stream': False,
        'top_p': 1,
        'api_key': None,
        'api_base': None,
        'organization': None,
        'messages': messages,
        'tools': tools,
        **kwargs,
    }

    hk = HashKey(data)

    res = llm_cache_chat.get(hk)
    if res:
        #print('cache hit')
        return res
    
    length = sum(len(str(obj)) for obj in messages)
    
    session = requests.Session()
    retry_limit = 12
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

        response = session.post(url=chat_url, headers=get_extra_header(), json=data, timeout=(120, 120))
        resp_json = response.json()

        if resp_json["code"] != 0 or response.status_code != 200 or not resp_json["data"]["choices"]:
            # print("response.status_code: ", response.status_code)
            if length > 200000:
                raise Exception(f"Token limit protect! Message length: {length}\n{resp_json}")
            if current_retry >= retry_limit:
                break
            else:
                time.sleep(2 ** current_retry)  # 防止tpm被打满
                current_retry += 1
                continue
        resp_json["data"]["choices"] = merge_list_of_dicts(resp_json["data"]["choices"])

        res = resp_json["data"]
        llm_cache_chat.put(hk, res)
        return res

    raise Exception(f"Failed to get response from LLM, Message length: {length}\n{resp_json}")

def send_request_openapi_meta(endpoint, api_config_key):
    client = openai.AzureOpenAI(
        azure_endpoint=endpoint,
        api_version="2024-03-01-preview",
        api_key=config.get(api_config_key),
        timeout=httpx.Timeout(timeout=420, connect=10),
    )

    def send_request_openapi(model, messages, tools, kwargs, orch_client):
        #orch_client.enqueue() ##########
        max_tokens = 8192  # range: [1, 8192]
        data = {
            'model': model,
            'messages': messages,
            'max_tokens': max_tokens,
            'tools': tools,
            **kwargs,
        }
        if 'gpt-5-' in model:
            # Unsupported value: 'temperature' does not support 0 with this model. Only the default (1) value is supported.
            if 'temperature' in data:
                del data['temperature']

            # Unsupported parameter: 'stop' is not supported with this model.
            if 'stop' in data:
                del data['stop']

            data['reasoning_effort'] = 'low' #if '-mini-' in model else 'medium'

        if 'gemini-3-' in model:
            data.setdefault('extra_body', {})['thinking'] = {'thinking_level': 'low', 'include_thoughts': True}

        hk = HashKey(data)

        res = llm_cache_chat.get(hk)
        if res:
            # print('cache hit')
            return res

        max_retries = 12
        retries = 0
        while retries < max_retries:
            try:
                completion = client.chat.completions.create(**data)
                if completion is None:
                    raise Exception("completion is None")

                if data.get('stream', False):
                    assert not data.get('tools', []), 'no tools'

                    resp_json = {
                        'choices': [{
                            'message': {
                                'role': 'assistant',
                                'content': '',
                                'refusal': None,
                                'annotations': None,
                                'audio': None,
                                'function_call': None,
                                'tool_calls': None,
                                'reasoning_content': '',
                            },
                            'finish_reason': None,
                            'index': 0,
                            'logprobs': None,
                        }],
                        'usage': {},
                    }

                    for ev in completion:
                        ev = ev.model_dump()
                        c = ev['choices']
                        if c:
                            assert len(c) == 1, f'choices len is {len(c)}'
                            c = c[0]
                            if c['finish_reason']:
                                resp_json['choices'][0]['finish_reason'] = c['finish_reason']
                            if c['delta'] and c['delta']['content']:
                                resp_json['choices'][0]['message']['content'] += c['delta']['content']
                        if ev.get('usage', None):
                            resp_json['usage'] = ev['usage']

                else:
                    resp_json = completion.model_dump()
                    assert resp_json["choices"], 'empty choices'
                    resp_json["choices"] = merge_list_of_dicts(resp_json["choices"])

                llm_cache_chat.put(hk, res)
                return resp_json
            except (openai.RateLimitError, openai.InternalServerError, openai.APITimeoutError, openai.APIConnectionError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError, AssertionError) as e:
                print(f"An error occurred: {type(e)} {e}")
                if any(s in str(e) for s in ['qpm limit, you can apply for', 'reach token limit, you can apply for', 'The system is currently experiencing high demand', 'Tokens Per Minute', 'Requests Per Minute', 'Gateway Time-out', 'Bad Gateway', '500:操作失败']):
                    if orch_client:
                        orch_client.enqueue()
                else:
                    if retries < max_retries:
                        time.sleep(5 * 1.5 ** retries)
                    retries += 1
            except Exception as e: # (openai.APIStatusError, openai.BadRequestError)
                print(f"A fatal error occurred: {type(e)} {e}")
                if '无法继续请求o系列模型' in str(e):
                    if orch_client:
                        orch_client.enqueue('openai_fucked')
                    continue

                if isinstance(e, openai.APIStatusError):
                    print('request:', data)
                    print('header:', e.response.headers)
                    print('body:', e.response.text)
                raise e


        print(f"Maximum retries ({max_retries}) exceeded.")
        return None

    return send_request_openapi

def send_request_raw_openai_meta(base_url, api_config_key):
    client = openai.OpenAI(
        base_url=base_url,
        api_key=config.get(api_config_key),
        timeout=httpx.Timeout(timeout=300, connect=10),
    )

    def send_request_raw_openai(model, messages, tools, kwargs, orch_client):
        max_tokens = 8192  # range: [1, 8192]
        data = {
            'model': model,
            'messages': messages,
            'max_tokens': max_tokens,
            'tools': tools,
            **kwargs,
        }
        if not tools: # Invalid 'tools': empty array. Expected an array with minimum length 1, but got an empty array instead.
            del data["tools"]

        hk = HashKey(data)

        res = llm_cache_chat.get(hk)
        if res:
            # print('cache hit')
            return res

        max_retries = 100
        retries = 0
        while retries < max_retries:
            try:
                completion = client.chat.completions.create(**data)
                if completion is None:
                    raise Exception("completion is None")

                if data.get('stream', False):
                    assert not data.get('tools', []), 'no tools'

                    resp_json = {
                        'choices': [{
                            'message': {
                                'role': 'assistant',
                                'content': '',
                                'refusal': None,
                                'annotations': None,
                                'audio': None,
                                'function_call': None,
                                'tool_calls': None,
                                'reasoning_content': '',
                            },
                            'finish_reason': None,
                            'index': 0,
                            'logprobs': None,
                        }],
                        'usage': {},
                    }

                    for ev in completion:
                        ev = ev.model_dump()
                        c = ev['choices']
                        if c:
                            assert len(c) == 1, f'choices len is {len(c)}'
                            c = c[0]
                            if c['finish_reason']:
                                resp_json['choices'][0]['finish_reason'] = c['finish_reason']
                            if c['delta'] and c['delta']['content']:
                                resp_json['choices'][0]['message']['content'] += c['delta']['content']
                        if ev.get('usage', None):
                            resp_json['usage'] = ev['usage']

                else:
                    # if completion.choices[0].message.content == "":
                    # raise Exception("completion.choices[0].message.content is empty")
                    resp_json = completion.model_dump()
                    resp_json["choices"] = merge_list_of_dicts(resp_json["choices"])

                llm_cache_chat.put(hk, res)
                return resp_json
            except (openai.RateLimitError, openai.InternalServerError, openai.APITimeoutError, openai.APIConnectionError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError, AssertionError) as e:
                print(f"An error occurred: {type(e)} {e}")
                if any(s in str(e) for s in []):
                    if orch_client:
                        orch_client.enqueue()
                else:
                    if retries < max_retries:
                        time.sleep(retries+1)
                    retries += 1
            except Exception as e: # (openai.APIStatusError, openai.BadRequestError)
                print(f"A fatal error occurred: {type(e)} {e}")

                if isinstance(e, openai.APIStatusError):
                    print('request:', data)
                    print('header:', e.response.headers)
                    print('body:', e.response.text)
                raise e

        print(f"Maximum retries ({max_retries}) exceeded.")
        return None

    return send_request_raw_openai

def send_request_ark_meta(base_url, api_config_key):
    def send_request_ark(model, messages, tools, kwargs, orch_client):
        max_tokens = 8192  # range: [1, 8192]
        data = {
            'model': model,
            'messages': messages,
            'max_tokens': max_tokens,
            'tools': tools,
            **kwargs,
        }
        if not tools:
            # Invalid 'tools': empty array. Expected an array with minimum length 1, but got an empty array instead.
            del data["tools"]

        hk = HashKey(data)

        res = llm_cache_chat.get(hk)
        if res:
            # print('cache hit')
            return res

        from volcenginesdkarkruntime import Ark
        client = Ark(
            base_url=base_url,
            api_key=config.get(api_config_key),
        )

        max_retries = 12
        retries = 0
        while retries < max_retries:
            try:
                completion = client.chat.completions.create(**data)
                if completion is None:
                    raise Exception("completion is None")

                # if completion.choices[0].message.content == "":
                # raise Exception("completion.choices[0].message.content is empty")
                resp_json = completion.model_dump()
                resp_json["choices"] = merge_list_of_dicts(resp_json["choices"])

                llm_cache_chat.put(hk, res)
                return resp_json
            except Exception as e:
                print(f"An error occurred: {e}")
                if retries < max_retries:
                    time.sleep(2 ** retries)
                retries += 1

        print(f"Maximum retries ({max_retries}) exceeded.")
        return None

    return send_request_ark

UPSTREAMS_PER_MODEL = {
    'aws_sdk_claude37_sonnet': send_request_devgpt,
    'aws_claude35_sdk_sonnet_v2': send_request_devgpt,
    'gpt-4o-2024-05-13': send_request_devgpt,
    'gemini-2.5-pro': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'gemini-3-pro-preview-new': send_request_openapi_meta('http://proxy.example.com:7891/openapi_proxy', 'open_api_key_intl'),
    'gemini-2.5-flash': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/multimodal/crawl', 'open_api_key_intl'),
    'gpt-4.1-2025-04-14': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'gpt-4.1-mini-2025-04-14': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'gpt-4.1-nano-2025-04-14': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'gpt-5-mini-2025-08-07': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    #'gpt-5-2025-08-07': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'gpt-5-2025-08-07': send_request_openapi_meta('http://proxy.example.com:7891/openapi_proxy', 'open_api_key_intl'),
    'gpt-5-codex-2025-09-15': send_request_openapi_meta('http://proxy.example.com:7891/openapi_proxy', 'open_api_key_intl'),
    'aws_claude3_haiku': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'aws_claude35_sdk_haiku': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    'gcp-claude4-sonnet': send_request_openapi_meta('https://gpt-i18n.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_intl'),
    #'deepseek-chat': send_request_raw_openai_meta('https://api.deepseek.com', 'personal_deepseek'),
    'volc-deepseek-v3': send_request_openapi_meta('https://search.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_search'),
    #'glm-4.7': send_request_raw_openai_meta('http://127.0.0.1:4000', 'litellm_master'),
    'glm-4.7': send_request_openapi_meta('https://search.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_search'),
    'Ark-deepseek-v3.2': send_request_openapi_meta('https://search.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_search_ds32'),
    'kimi-k2-0711-preview': send_request_openapi_meta('https://search.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_search'),
    'openai_qwen3-235b-a22b-instruct-2507': send_request_openapi_meta('https://search.example.com/gpt/openapi/online/v2/crawl', 'open_api_key_search'),
    'ep-20250805213822-rs2x7': send_request_ark_meta('https://ark.example.com/api/v3', 'ark_api_key'),
}

def get_llm_response(model: str, messages, tools, kwargs, orch_client):
    upstream = UPSTREAMS_PER_MODEL[model]
    # time.sleep(10)
    decoded_answer = []
    finish_reason = []
    assistant_response = upstream(model, messages, tools, kwargs, orch_client)
    if not assistant_response:
        raise RuntimeError('no response from api')
    # print(assistant_response)
    for choice in assistant_response["choices"]:
        decoded_answer.append(choice["message"])
        finish_reason.append(choice["finish_reason"])
    return decoded_answer, finish_reason, assistant_response["usage"]

if __name__ == "__main__":
    print(get_llm_response(
        "glm-4.7",
        [
                {"role": "system", "content": "You respond to what the user says."},
                {"role": "user", "content": "hello"},
        ],
        [{
            "type": "function",
            "function": {
                "name": "analyze",
                "description": "Use this tool when you analyze something. It will not obtain new information or make any changes to the repository, but just report the insights to the user. Use it when complex analysis or brainstorming is needed. For example, if you explore the repo and discover the source of a bug, call this tool to brainstorm several unique ways of fixing the bug, and assess which change(s) are likely to be simplest and most effective. Alternatively, if you receive some test results, call this tool to brainstorm ways to fix the failing tests.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "description": "Outcome of your analysis, which will be shown to the user.",
                        },
                    },
                    "required": ["content"],
                },
            },
        }],
        dict(temperature = 0.0, n = 1, stream=False),
        None,
    ))
