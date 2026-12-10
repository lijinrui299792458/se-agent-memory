import os
import json
def patches2jsonl(predict, swe_bench_tasks, model_name, output_dir):
    # 遍历output_dir，筛选出所有完成求解的instance_id
    has_been_finished = set()
    for file_name in os.listdir(output_dir):
        # 判断是不是文件
        if not os.path.isfile(os.path.join(output_dir, file_name)):
            continue
        with open(os.path.join(output_dir, file_name), 'r') as file:
            content = file.read()
            if "This instance has been successfully resolved!!" in content:
                instance_id = file_name[5:-4]
                has_been_finished.add(instance_id)

    patches_list = []
    empty_patch = []
    with os.scandir(predict) as entries:
        # 使用list()将ScandirIterator转换为列表
        entries = list(os.scandir(predict))

        # 使用sort()对文件项进行排序，基于文件名
        entries.sort(key=lambda entry: entry.name)
        for entry in entries:
            if entry.is_file():  
                itm = {}
                file_name = entry.name
                itm["model_name_or_path"] = model_name
                print(file_name)
                # itm["instance_id"] = file_name.replace("_1.patch", '').strip()
                instance_id = file_name[:-8].strip()
                itm["instance_id"] = instance_id
                if instance_id not in has_been_finished: # 只往文件中写入已经求解成功的instance
                    continue
                with open(os.path.join(predict, entry.name), 'r', encoding='utf-8') as file:
                    itm["model_patch"] = file.read()
                patches_list.append(itm)
    with open(swe_bench_tasks) as file:
        swebench = json.load(file)
    for instance in swebench:
        have_patch = False
        for patch in patches_list:
            if(instance["instance_id"] == patch["instance_id"]):
                have_patch = True
                break
        if not have_patch:
            itm = {}
            itm["model_name_or_path"] = model_name
            itm["instance_id"] = instance["instance_id"]
            itm["model_patch"] = ""
            empty_patch.append(itm)
    patches_list = patches_list + empty_patch
    return patches_list


import argparse

parser = argparse.ArgumentParser(description="Example script to show usage of argparse")

# 添加一个命令行参数 'model_name'
parser.add_argument('--model_name', type=str, required=True, help='Name of the model to use')
parser.add_argument('--predictions_path', type=str, required=True, help='predictions path')
parser.add_argument('--swe_bench_tasks', type=str, required=True, help='Name of the model to use')
parser.add_argument('--output_dir', type=str, required=True, help='Name of the model to use')

# 解析命令行参数
args = parser.parse_args()

# 访问 model_name 参数
print(f'The model name is: {args.model_name}')

prediction_json = patches2jsonl(args.predictions_path, args.swe_bench_tasks, args.model_name, args.output_dir)
result_path = args.output_dir + '/' + args.model_name
if not os.path.exists(result_path):
    os.makedirs(result_path) 

prediction_json_map = {}
for item in prediction_json:
    prediction_json_map[item["instance_id"]] = item
prediction_json = list(prediction_json_map.values())
with open(result_path +'/all_preds.jsonl', 'w') as file:
    for item in prediction_json:
        json_str = json.dumps(item)
        file.write(json_str + '\n')