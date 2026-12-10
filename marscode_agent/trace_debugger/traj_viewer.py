import os
import jsonlines
import json

OTHER_TECHS = "other_techs"

traj_suffix_map = {
    "OpenHands": "json",
    "solver": "json",
    "tools_claude": "log",
    "composio": "json",
    "emergent": "traj",
    "gru": "json",
    "honeycomb": "json",
    "marscode": "json",
}
def json_to_jsonl(input_file, output_file):
    with open(input_file, 'r') as json_file:
        data = json.load(json_file)

    with open(output_file, 'w') as jsonl_file:
        for item in data:
            jsonl_file.write(json.dumps(item) + '\n')

def process_jsonl_file(jsonl_file, output_directory):
    """
    处理 JSONL 文件，生成每个 instance_id 的 .patch 文件
    """
    # 确保输出目录存在
    if not os.path.exists(output_directory):
        os.makedirs(output_directory)
    
    with open(jsonl_file, 'r') as file:
        for line in file:
            data = json.loads(line)
            instance_id = data.get("instance_id")
            model_patch = data.get("model_patch")
            
            if instance_id and model_patch:
                # 生成 .patch 文件名
                patch_file_name = f"{instance_id}.patch"
                patch_file_path = os.path.join(output_directory, patch_file_name)
                
                # 将 model_patch 写入 .patch 文件
                with open(patch_file_path, 'w') as patch_file:
                    patch_file.write(model_patch)

def execlusive_instances(tool_paths):
    """
    从tool_paths中的所有工具中获取各个工具独占的instance id
    """
    results = {}
    tool_resolved_list = {}
    for tool_path in tool_paths:
        tool_name = os.path.basename(tool_path)
        if OTHER_TECHS not in tool_path:
            for file in os.listdir(tool_path):
                if file.endswith(".json"):
                    file_path = os.path.abspath(os.path.join(tool_path, file))
                    result_json = json.load(open(file_path, 'r'))
                    tool_resolved_list[tool_name] = set(result_json["resolved_ids"])
                break

        else:
            result_path = os.path.join(tool_path, "results/results.json")
            result_json = json.load(open(result_path, 'r'))
            tool_resolved_list[tool_name] = set(result_json["resolved"])
    
    unique_cases_map = {}
    for tool, current_set in tool_resolved_list.items():
        # 创建一个空集合来存储其他工具的所有实例
        all_other_instances = set()
        
        # 遍历其他工具的实例集合，并将它们合并到all_other_instances中
        for other_tool, other_set in tool_resolved_list.items():
            if other_tool != tool:
                all_other_instances.update(other_set)
        
        # 计算当前工具独特的实例
        unique_elements = current_set - all_other_instances
        
        # 将结果存储在字典中
        unique_cases_map[tool] = unique_elements
    
    return unique_cases_map

def pretty_patch(patch):
    """
    patch太长不输出
    """
    lines = patch.split('\n')
    if len(lines) > 30:
        return '\n'.join(lines[:30]) + '\n...'
    else:
        return '\n'.join(lines)

def generate_github_pr_url(instance_id):
    """
    根据实例ID生成GitHub Pull Request文件页面的URL
    """
    # 假设实例ID的格式为： organization__repository-pr_number
    org_repo, pr_number = instance_id.rsplit("-", 1)
    organization, repository = org_repo.split("__", 1)

    # 生成GitHub PR文件页面的URL
    url = f"https://github.com/{organization}/{repository}/pull/{pr_number}/files"
    
    return url

def extract_patch_and_traj(tool_path, instance_id):
    """
    从工具路径中提取生成的补丁和轨迹文件的路径
    在tool_path目录下的all_preds.jsonl文件中查询instance_id以提取补丁
    在trajs目录下根据instance id获取对应的轨迹文件路径
    """
    patch_content = "File not found"
    if "OpenHands" in tool_path:
        all_preds_path = os.path.join(tool_path, "all_preds_filtered.jsonl")
    else:
        all_preds_path = os.path.join(tool_path, "all_preds.jsonl")


    

    traj_suffix = "json"
    for tool_name, suffix in traj_suffix_map.items():
        if tool_name in tool_path:
            traj_suffix = suffix
            break
    
    if os.path.exists(all_preds_path):
        with jsonlines.open(all_preds_path) as reader:
            for obj in reader:
                if obj.get('instance_id') == instance_id:
                    patch_content = obj.get('model_patch', "File not found")
                    break

    traj_file = os.path.join(tool_path, "trajs", f"{instance_id}.{traj_suffix}")
    print(traj_file)
    if not os.path.exists(traj_file):
        traj_file = "File not found"
    
    return patch_content, traj_file

def extract_patch_and_traj_marscode(tool_path, instance_id):
    patch_content = "File not found"
    all_preds_path = os.path.join(tool_path, "all_preds.jsonl")

    if os.path.exists(all_preds_path):
        with jsonlines.open(all_preds_path) as reader:
            for obj in reader:
                if obj.get('instance_id') == instance_id:
                    patch_content = obj.get('model_patch', "File not found")
                    break

    traj_file = os.path.join(tool_path, "output", f"task_{instance_id}.log")

    if not os.path.exists(traj_file):
        traj_file = "File not found"
    
    return patch_content, traj_file

def generate_markdown(instance_ids, tool_paths, gt_path, output_file):
    with open(os.path.join(gt_path, "gt_searcher.json"), "r") as file:
        file_locs_gt = json.load(file)
    with open(output_file, 'w') as md_file:
        for instance_id in instance_ids:
            md_file.write(f'# {instance_id}\n')
            url = generate_github_pr_url(instance_id)
            for tool_path in tool_paths:
                tool_name = os.path.basename(tool_path)

                

                if OTHER_TECHS not in tool_path:
                    patch_path = os.path.join(tool_path, "patch_final")
                    if not os.path.exists(patch_path):
                        process_jsonl_file(os.path.join(tool_path, "all_preds.jsonl"), patch_path)

                    patch, traj = extract_patch_and_traj_marscode(tool_path, instance_id)

                    patch_url = tool_path + "/patch_final/" + instance_id + ".patch"
                else:
                    patch_path = os.path.join(tool_path, "patch_filtered")
                    if not os.path.exists(patch_path):
                        process_jsonl_file(os.path.join(tool_path, "all_preds.jsonl"), patch_path)

                    patch, traj = extract_patch_and_traj(tool_path, instance_id)

                    patch_url = tool_path + "/patch_filtered/" + instance_id + ".patch"

                
                # patch = pretty_patch(patch)
                
                md_file.write(f'## {tool_name}\n')
                md_file.write(f'**[Traj Path]({traj})**\n\n')
                md_file.write(f'**[Golden Patch]({url})**\n\n')
                md_file.write(f'**[Generated Patch]({patch_url}):**\n')
                if patch != "File not found":
                    md_file.write(f'```diff\n{patch}\n```\n')
                else:
                    md_file.write(f'{patch}\n')

                # 定位结果分析
                file_loc_path = os.path.join(tool_path, "file_locations.json")
                with open(file_loc_path, "r") as loc_file:
                    file_locs = json.load(loc_file)
                common = [item for item in file_locs[instance_id] if item in file_locs_gt[instance_id]]
                tech_unique = [item for item in file_locs[instance_id] if item not in file_locs_gt[instance_id]]
                gt_unique = [item for item in file_locs_gt[instance_id] if item not in file_locs[instance_id]]
                md_file.write(f'**Fault Localization:**\n\n')
                md_file.write(f'```diff\nPredicted:\n')
                for item in common:
                    md_file.write(f"{item} ✅\n")
                for item in tech_unique:
                    md_file.write(f"{item}\n")
                md_file.write(f'\nMissing:\n')
                for item in gt_unique:
                    md_file.write(f"{item} ❌\n")
                md_file.write("```\n")

                # reproduce结果分析
                reproduce_path = os.path.join(tool_path, "reproduce_info.json")
                with open(reproduce_path, "r") as reproduce_file:
                    reproduce_info = json.load(reproduce_file)
                md_file.write(f'**Reproduce:**\n\n')
                if OTHER_TECHS not in tool_path:
                    md_file.write(f'- Reproduce Script Path:\n')
                    md_file.write(f'`reproduce.py`\n')
                    md_file.write(f'- Reproduce Script Source Code:\n')
                    md_file.write(f'```python\n' + f'{reproduce_info[instance_id]["reproduce_script"]}\n' + f'```\n')
                    md_file.write(f'- Before Fix Execution:\n')
                    md_file.write(f'```python\n' + f'{reproduce_info[instance_id]["before_fix_run_result"]}\n' + f'```\n')
                    md_file.write(f'- After Fix Execution:\n')
                    md_file.write(f'```python\n' + f'{reproduce_info[instance_id]["after_fix_run_result"]}\n' + f'```\n')
                    md_file.write(f'- Reproduce Response:\n')
                    md_file.write(f'```python\n' + f'{reproduce_info[instance_id]["reproduce_response"]}\n' + f'```\n')
                else:
                    for repro_path in reproduce_info[instance_id]:
                        md_file.write(f'- Reproduce Script Path:\n')
                        md_file.write(f'`{repro_path}`\n')
                        md_file.write(f'- Reproduce Script Source Code:\n')
                        md_file.write(f'```python\n' + f'{reproduce_info[instance_id][repro_path]["reproduce_script"]}\n' + f'```\n')
                        md_file.write(f'- Before Fix Execution:\n')
                        md_file.write(f'```python\n' + f'{reproduce_info[instance_id][repro_path]["before_fix_run_result"]}\n' + f'```\n')
                        md_file.write(f'- Before Fix Response:\n')
                        md_file.write(f'```python\n' + f'{reproduce_info[instance_id][repro_path]["before_fix_response"]}\n' + f'```\n')
                        md_file.write(f'- After Fix Execution:\n')
                        md_file.write(f'```python\n' + f'{reproduce_info[instance_id][repro_path]["after_fix_run_result"]}\n' + f'```\n')
                        md_file.write(f'- After Fix Response:\n')
                        md_file.write(f'```python\n' + f'{reproduce_info[instance_id][repro_path]["after_fix_response"]}\n' + f'```\n')
            md_file.write('\n')

if __name__ == "__main__":

    tool_paths = ["/mnt/experiments_other_techs/verified/rank_1_score_53.00_20241029_OpenHands-CodeAct-2.1-sonnet-20241022", 
                    # "/mnt/experiments_other_techs/verified/rank_2_score_50.00_20241028_solver",
                    "/mnt/experiments/20241029_new_claude"]  # 示例工具路径

    gt_path = "/mnt/ground_truth/verified/"
    
    instance_ids = list(execlusive_instances(tool_paths)["rank_1_score_53.00_20241029_OpenHands-CodeAct-2.1-sonnet-20241022"])

    print(instance_ids)

    output_file = "results.md"

    generate_markdown(instance_ids, tool_paths, gt_path, output_file)

