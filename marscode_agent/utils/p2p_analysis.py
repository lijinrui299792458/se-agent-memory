# 读取文件

result_dict = []
post = set()
result = set()
with open("p2p_result_1.txt", "r") as f:
    for line in f.readlines():
        line = line.strip()

        pattern = r" to global queues. instance_id: (\S+),"
        import re
        match = re.search(pattern, line)

        if match:
            instance_id = match.group(1)  # 获取捕获组中的文本
            print(f"instance_id: {instance_id}")
            post.add(instance_id)

with open("p2p_result_1.txt", "r") as f:
    for line in f.readlines():
        line = line.strip()

        if line.startswith("{'instance_id': "):
            result_dict.append(eval(line))
            result.add(eval(line)["instance_id"])

with open("p2p_result_2.txt", "r") as f:
    for line in f.readlines():
        line = line.strip()

        if line.startswith("{'instance_id': "):
            result_dict.append(eval(line))
            result.add(eval(line)["instance_id"])

with open("p2p_result_3.txt", "r") as f:
    for line in f.readlines():
        line = line.strip()

        if line.startswith("{'instance_id': "):
            result_dict.append(eval(line))
            result.add(eval(line)["instance_id"])

import json
json.dump(result_dict, open("p2p_result.json", "w"), indent=4)

import pandas as pd

# 读取JSON文件
json_file_path = 'p2p_result.json'
data = pd.read_json(json_file_path)

# 保存为CSV文件
csv_file_path = 'output.csv'
data.to_csv(csv_file_path, index=False)


