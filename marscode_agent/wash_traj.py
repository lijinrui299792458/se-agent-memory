import argparse
import json
import os
import sys
from datetime import datetime

def get_searcher_trace(searcher_log, instance_list):
    data_list = {}
    for instance in instance_list:
        instance_id = instance["instance_id"].strip()
        log_path = ''
        for i in range(1, 30):
            log_name = f"{instance_id}_{i}.txt"
            if log_name in os.listdir(searcher_log):
                log_path = os.path.join(searcher_log, log_name)
        
        if len(log_path) == 0:
            data_list[instance_id] = []
            continue
        
        data_list[instance_id] = []
        with open(log_path, 'r') as file:
            rawdata = file.read()
            rawdata = eval(rawdata)
            traj = []
            for item in rawdata:
                if item["agent"] != "searcher":
                    continue
                traj.append(item)
            data_list[instance_id] = traj
    
    return data_list

def replace_segment_in_list(traj_list, new_segment):
    start_index, end_index = -1, -1
    
    # 查找需要替换的元素段的起始和结束索引
    for i in range(len(traj_list)):
        if traj_list[i].get('agent') == 'symbol_planner':
            if start_index == -1:
                start_index = i
            end_index = i
    
    # 确保找到了需要替换的段
    if start_index != -1 and end_index != -1:
        # 使用切片操作替换段
        traj_list[start_index:end_index+1] = new_segment
    
    return traj_list

def extract_lines_containing_substring(text, substring):
    # 将字符串按行分割
    lines = text.split('\n')
    
    # 提取包含特定子串的行
    extracted_lines = [line for line in lines if substring in line]
    
    # 将这些行重新组合成一个新的字符串，使用换行符连接
    new_text = '\n'.join(extracted_lines)
    
    return new_text

def split_with_two_substrings(text, substr1, substr2):
    # 首先按第一个子串进行分割
    parts = text.split(substr1)
        
    final_parts = []
    
    # 对每个部分再按第二个子串进行分割
    for part in parts:
        final_parts.extend(part.split(substr2))
    
    return final_parts

def get_debugger_trace(debugger_log, instance_list):
    data_list = {}
    for instance in instance_list:
        instance_id = instance["instance_id"].strip()
        log_path = ''
        for i in range(1, 30):
            log_name = f"{instance_id}_{i}.txt"
            if log_name in os.listdir(debugger_log):
                log_path = os.path.join(debugger_log, log_name)
        
        if len(log_path) == 0:
            data_list[instance_id] = []
            continue
        
        data_list[instance_id] = []
        with open(log_path, 'r') as file:
            rawdata = file.read()
            rawdata = eval(rawdata)
            data_list[instance_id] = rawdata

    return data_list



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Script to handle paths.")
    parser.add_argument("--instances_path", required=True, help="Path to instances JSON file")
    parser.add_argument("--searcher_path", required=True, help="Path to the log directory")
    parser.add_argument("--debugger_path", required=True, help="Path to the patches directory")
    parser.add_argument("--output_path", required=True, help="Path to the output directory")
    args = parser.parse_args()

    with open(args.instances_path, 'r') as file:
        rawdata = file.read()
        jsonList = json.loads(rawdata)

    debugger_trace = get_debugger_trace(args.debugger_path, jsonList)
    searcher_trace = get_searcher_trace(args.searcher_path, jsonList)

    for instance in jsonList:
        use_dynamic = False
        use_static = False
        instance_id = instance["instance_id"]
        traj = searcher_trace[instance_id][1:] + debugger_trace[instance_id][1:]
        final_traj = []
        for item in traj:
            if 'cost_tokens' in item:
                continue
            if item['agent'] == 'expert':
                use_dynamic = True
            if item['agent'] == 'symbol_planner':
                use_static = True
            if "Act as an code owner. Follow the user's Edit Instructions to e" in item['content']:
                continue
            if "Act as an expert software developer. Always use best practices w" in item['content']:
                continue
            final_traj.append(item)
        
        output_path = '/mnt/experiments/20240912/output/task_' + instance_id + '.log'
        with open(output_path, 'r', encoding='utf-8') as file:
            output_content = file.read()
        if use_dynamic:
            if 'reproduce_judger answer -' in output_content:
                reproduce_judger = {}
                reproduce_judger["agent"] = 'reproduce_judger'
                reproduce_judger["content"] = output_content.split('reproduce_judger answer -')[-1].split('{\'process_id\'')[0]
                reproduce_judger['role'] = 'assistant'
                for index, item in enumerate(final_traj):
                    if item['agent'] == 'expert':
                        if index == len(final_traj) - 1: # 是最后一个元素
                            final_traj.append(reproduce_judger)
                            break
                        elif final_traj[index + 1]['agent'] != 'expert':
                            final_traj.insert(index + 1, reproduce_judger) 
                            break
                        else:
                            continue
        
        if use_static:
            planer_trajs = []
            if "--------------------- plan " in output_content:
                plan_traj_str = output_content.split("--------------------- plan ")[-1]
                
                each_plan_str = plan_traj_str.split('gpt4o -')
                each_plan_str.pop()

                for plan_str in each_plan_str:
                    plan_traj_list = split_with_two_substrings(plan_str,'planner answer-','system response-')
                    plan_traj_list.pop(0)
                    plan_traj_list.pop()
                    
                    current_planer_traj = []
                    for index, item in enumerate(plan_traj_list):
                        planner = {}
                        if index % 2 ==0:
                            planner["agent"] = "edit_planner"
                            planner['content'] = item
                            planner['role'] = 'assistant'
                        else:
                            planner["agent"] = "edit_planner"
                            planner['content'] = item
                            planner['role'] = 'system'
                        current_planer_traj.append(planner)
                    planer_trajs.append(current_planer_traj)
                
                print(f"{instance_id} planer_trajs len: ", len(planer_trajs))
                    
            if '[CANDIDATE PLANS]' in output_content:
                plans_str = output_content.split("[CANDIDATE PLANS]")[-1].split("######################################## Symbol")[0]
                plan_list = plans_str.split('====================================================================================================')

                choice_index = extract_lines_containing_substring(plan_list[-1], 'final vote for:')
                choice_index = int(choice_index.replace('final vote for:', '').strip())
                print(choice_index)
                if choice_index == 0 or choice_index == 1:
                    planer_traj = planer_trajs[0]
                elif choice_index == 2 or choice_index == 3:
                    planer_traj = planer_trajs[1]
                else:
                    planer_traj = planer_trajs[2]
                planner = {}
                planner["agent"] = "edit_planner"
                planner['content'] = plan_list[choice_index].replace(f'[Plan {choice_index}]: ', '')
                planner['role'] = 'assistant'
                planer_traj.append(planner)

            print("planer traj: ", len(planer_traj))

            final_traj = replace_segment_in_list(final_traj, planer_traj)
            
                


        trajectory_json = json.dumps(final_traj, indent=4, sort_keys=True, ensure_ascii=False)
        
        filename = f"{instance_id}.json"
        with open(os.path.join(args.output_path, filename), 'w', encoding='utf-8') as file:
            file.write(f"{trajectory_json}\n")
