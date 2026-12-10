
# 读取一个文件夹下的所有文件
import os
import json
from constant import *

def extract_last_result(directory_path):
    results = {}
    # 遍历文件夹中的每个文件
    for filename in os.listdir(directory_path):
        file_path = os.path.join(directory_path, filename)
        # 确认文件路径指向的是文件（防止处理文件夹）
        if os.path.isfile(file_path):
            try:
                # 读取文件内容
                with open(file_path, 'r', encoding='utf-8') as file:
                    content = file.read()
                    data = eval(content)
                    if "ERROR! The problem has not been solved yet." not in content:
                        continue
                    # 确认文件内容是一个列表，且最后一个元素是字典
                    if isinstance(data, list) and len(data) > 0:
                        last_map = data[-1]
                        if isinstance(last_map, dict) and 'content' in last_map:
                            results[filename] = last_map['content']
                        else:
                            print(f"文件 {file_path} 格式错误, 缺少 'result' 字段或内容不是字典")
            except json.JSONDecodeError:
                print(f"文件 {file_path} 无法解析为 JSON 格式")
            except Exception as e:
                print(f"处理文件时出错 {file_path}: {e}")
    return results

def extract_turns(directory_path, plan_a_mark):
    results = {}
    num_a = 0
    turn_a = 0
    num_b = 0
    turn_b = 0
    # 遍历文件夹中的每个文件
    for filename in os.listdir(directory_path):
        file_path = os.path.join(directory_path, filename)
        # 确认文件路径指向的是文件（防止处理文件夹）
        if os.path.isfile(file_path):
            try:
                # 读取文件内容
                with open(file_path, 'r', encoding='utf-8') as file:
                    content = file.read()
                    data = eval(content)
                    if plan_a_mark not in content:
                        num_b = num_b + 1
                        turn_b = turn_b + len(data)
                    else:
                        num_a = num_a + 1
                        turn_a = turn_a + len(data)
                    
            except json.JSONDecodeError:
                print(f"文件 {file_path} 无法解析为 JSON 格式")
            except Exception as e:
                print(f"处理文件时出错 {file_path}: {e}")
    print("num_a: ", num_a)
    print("turn_a: ", turn_a)
    print("num_b: ", num_b)
    print("turn_b: ", turn_b)

def extract_pass_p2p(directory_path):
    results = {}
    # 遍历文件夹中的每个文件
    for filename in os.listdir(directory_path):
        file_path = os.path.join(directory_path, filename)
        # 确认文件路径指向的是文件（防止处理文件夹）
        if os.path.isfile(file_path):
            instance_id = filename[0:-6]
            turn = filename[-5]
            if results.get(instance_id) is None:
                results[instance_id] = int(turn)
            else:
                results[instance_id] = max(results[instance_id], int(turn))
            
    return results
            

def get_num_plan(directory_path):
    '''
    看manager agent后第一个出来的agent是editor还是expert
    '''
    results = {}
    set_a = set()
    set_b = set()
    # 遍历文件夹中的每个文件
    items = os.listdir(directory_path)
    # 按照字典序排序
    sorted_items = sorted(items)
    for filename in sorted_items:
        file_path = os.path.join(directory_path, filename)
        # 确认文件路径指向的是文件（防止处理文件夹）
        if os.path.isfile(file_path):
            try:
                # 读取文件内容
                with open(file_path, 'r', encoding='utf-8') as file:
                    content = file.read()
                    data = eval(content)
                    instance_id = filename[0:-6]
                    # print(instance_id)

                    next_agent = ''
                    for i in range(len(data)):
                        # assert i < len(data) - 1
                        d = data[i]
                        d_next = data[i+1]
                        if d.get('agent') == 'manager' and d_next.get('agent') != 'manager':
                            next_agent = d_next.get('agent')
                            break
                    
                    if 'editor' in next_agent:
                        if instance_id in set_a:
                            set_a.remove(instance_id)
                        set_b.add(instance_id)
                    else:
                        assert next_agent == 'expert' or next_agent == 'reproducer'
                        if instance_id in set_b:
                            set_b.remove(instance_id)
                        set_a.add(instance_id)
                    
            except json.JSONDecodeError:
                print(f"文件 {file_path} 无法解析为 JSON 格式")
            except Exception as e:
                print(f"处理文件时出错 {file_path}: {e}")
    print("set_a: ", len(set_a))
    print("set_b: ", len(set_b))
    print("manager initial plan a:", ", ".join(set_a))
    print("=" * 50)
    print("manager initial plan b:", ", ".join(set_b))
    return set_a, set_b


def get_num_plan_actual(directory_path, resolved):
    '''
    实际解这个case用的方案，需要通过看这个log是以什么agent结束的，如果是以editor结束，那么就是plan b，否则就是plan a
    '''
    results = {}
    set_a = set()
    set_b = set()
    # 遍历文件夹中的每个文件
    items = os.listdir(directory_path)
    # 按照字典序排序
    sorted_items = sorted(items)
    for filename in sorted_items:
        file_path = os.path.join(directory_path, filename)
        # 确认文件路径指向的是文件（防止处理文件夹）
        if os.path.isfile(file_path):
            try:
                # 读取文件内容
                with open(file_path, 'r', encoding='utf-8') as file:
                    content = file.read()
                    data = eval(content)
                    instance_id = filename[0:-6]
                    d = data[-1]
                    if "editor" in d.get('agent'):
                        if instance_id in set_a:
                            set_a.remove(instance_id)
                        set_b.add(instance_id)
                    else:
                        assert d.get('agent') == 'expert' or d.get('agent') == 'programmer'
                        if instance_id in set_b:
                            set_b.remove(instance_id)
                        set_a.add(instance_id)
                    
            except json.JSONDecodeError:
                print(f"文件 {file_path} 无法解析为 JSON 格式")
            except Exception as e:
                print(f"处理文件时出错 {file_path}: {e}")
    print("set_a: ", len(set_a))
    print("set_b: ", len(set_b))
    solved_a = set()
    solved_b = set()
    for item in resolved:
        if item in set_a:
            solved_a.add(item)
        elif item in set_b:
            solved_b.add(item)
    return set_a, set_b, solved_a, solved_b

def generate_excel():
    set_a1, set_b1 = get_num_plan(os.path.expanduser('./experiments/multi+reset+searcher+vote/log'))
    resolved1 = resolved_20240705 

    num_error = 0
    for key, value in manager_ground_truth.items():
        if key in set_a1 and value == "B":
            num_error += 1
            print(key)
    print(num_error / len(manager_ground_truth))

    set_a2, set_b2 = get_num_plan(os.path.expanduser('./experiments/20240706/log'))
    resolved2 = resolved_20240706

    num_error = 0
    for key, value in manager_ground_truth.items():
        if key in set_a2 and value == "B":
            num_error += 1
            print(key)
    print(num_error / len(manager_ground_truth))

    set_a3, set_b3 = get_num_plan(os.path.expanduser('./experiments/20240709/log'))
    resolved3 = resolved_20240709

    num_error = 0
    for key, value in manager_ground_truth.items():
        if key in set_a3 and value == "B":
            num_error += 1
            print(key)
    print(num_error / len(manager_ground_truth))


    resolved4 = agentless

    instance_id = []
    for item in swe_bench_lite:
        instance_id.append(item['instance_id'])
    
    data = {}
    result = {}
    for instance in instance_id:
        temp = []
        vote_a = 0
        vote_b = 0
        if instance in set_a1:
            temp.append("A")
        else:
            temp.append("B")
        
        if instance in resolved1:
            temp.append(1)
            if instance in set_a1:
                vote_a += 1
            else:
                vote_b += 1
        else:
            temp.append(0)
        
        if instance in set_a2:
            temp.append("A")
        else:
            temp.append("B")
        if instance in resolved2:
            temp.append(1)
            if instance in set_a2:
                vote_a += 1
            else:
                vote_b += 1
        else:
            temp.append(0)
        
        if instance in set_a3:
            temp.append("A")
        else:
            temp.append("B")
        if instance in resolved3:
            temp.append(1)
            if instance in set_a3:
                vote_a += 1
            else:
                vote_b += 1
        else:
            temp.append(0)

        temp.append("B")
        if instance in resolved4:
            temp.append(1)
            vote_b += 1
        else:
            temp.append(0)
        
        if vote_a == vote_b:
            temp.append("AB")
        elif vote_a > vote_b:
            temp.append("A")
            result[instance] = "A"
        else:
            temp.append("B")
            result[instance] = "B"
        
        # 进行投票，如果A的票和B的票一样多，则选AB，否则选多的
        data[instance] = temp

    print(result)
    output_file = 'manager_a_b.csv'
    import csv
    # 打开文件进行写入
    with open(output_file, mode='w', newline='') as file:
        writer = csv.writer(file)
        # 遍历字典并写入文件
        writer.writerow(['instance_id', '0705', 'R1', '0706', 'R2', '0709', 'R3', 'agentless', 'R4', 'final'])
        for key, values in data.items():
            # 合并键和对应的值到一个列表
            row = [key] + values
            # 写入行到CSV文件
            writer.writerow(row)

    print(f"Data has been written to {output_file}")
        

        
def get_backup_instances(directory_path):
    # 获取directory_path上一级目录
    parent_directory = os.path.dirname(directory_path)
    output_directory = os.path.join(parent_directory, "output")
    result = set()
    # 遍历output_directory下的每一个文件
    for filename in os.listdir(output_directory):
        # 确认文件路径指向的是文件（防止处理文件夹）
        if os.path.isfile(os.path.join(output_directory, filename)):
            # 读取文件内容
            with open(os.path.join(output_directory, filename), 'r', encoding='utf-8') as file:
                content = file.read()
                if "backup_patch trigged" in content:
                    instance_id = filename[5:-4]
                    result.add(instance_id)
    return result

    

# 使用示例
directory_path = os.path.expanduser('./experiments/20240723/log')
resolved = resolved_20240723
init_set_a, init_set_b = get_num_plan(directory_path)
print("init_set_a: ", len(init_set_a))
print("init_set_b: ", len(init_set_b))

set_a, set_b, solved_a, solved_b = get_num_plan_actual(directory_path, resolved)
print("actual_set_a: ", len(set_a))
print("actual_set_b: ", len(set_b))
print("actual_solved_a: ", len(solved_a))
print("actual_solved_b: ", len(solved_b))

# backup_instances = get_backup_instances(directory_path)
# print(len(backup_instances))
# print(set(backup_instances) & set(resolved_20240718))

# print("*" * 50)
# res = set_a - solved_a - backup_instances
# print(res)

# reproducer_false_positive = len(set_a - solved_a - backup_instances) / len(set_a - backup_instances)
# print(reproducer_false_positive)

