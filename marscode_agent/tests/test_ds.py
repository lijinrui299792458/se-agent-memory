import json
import os
import requests
# 字节云服务账号
byteCloudSecret = os.getenv("BYTE_CLOUD_SECRET", "")
if __name__ == "__main__":
    # 签发字节云 JWT
    auth = requests.get('https://cloud.example.com/auth/api/v1/jwt',headers={
        "Authorization": "Bearer "+byteCloudSecret,
    })
    token = auth.headers.get('X-Jwt-Token')
    # print(token)
    # exit(0)
    # 请求模型
    response = requests.post(
        'https://devgpt.example.com/v1/chat/completions',
        headers={'X-Jwt-Token':token, 'content-type':'application/json'}, 
        data=json.dumps({
            "model": "codeds_coder_v2_5",
            "stream": False,
            "temperature": 0.1,
            "messages": [
                {
                "role": "user",
                "content": "什么是内存泄漏"
                }
            ]
        }))
    # 输出 logid，方便服务端报错时查询日志
    print("logid: ", response.headers["x-tt-logid"])
    response.raise_for_status()
    result = response.json()
    print(result)
    # print(result['data']['choices'][0]['message']['content'], end='\n -----------------------------------------------\n\n')
    import requests
def send_request(url, data, headers):
    try:
        response = requests.post(url, json=data, headers=headers)
        response.raise_for_status()  # Raises an HTTPError for bad responses
        return response.text
    except requests.exceptions.RequestException as err:
        print(response.headers['X-Tt-Logid'])
        return f"Error: {err}"