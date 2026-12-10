import re
import sys
from collections import defaultdict
from constant import *

def parse_patch(patch_content):
    diff_file_re = re.compile(r'^diff --git a/(.*?) b/.*')
    class_re = re.compile(r'^\+class\s+(\w+)')
    function_re = re.compile(r'^\+def\s+(\w+)')
    func_header_re = re.compile(r'^@@ .* @@\s*def\s+(\w+)')
    classes = set()
    functions = set()
    files = set()
    current_file = None

    for line in patch_content.split('\n'):
        file_match = diff_file_re.match(line)
        if file_match:
            current_file = file_match.group(1)
            files.add(current_file)
            continue

        if current_file:
            class_match = class_re.match(line)
            if class_match:
                classes.add(class_match.group(1))

            function_match = function_re.match(line)
            if function_match:
                functions.add(function_match.group(1))

            func_header_match = func_header_re.match(line)
            if func_header_match:
                functions.add(func_header_match.group(1))
    
    return len(files), len(classes), len(functions)




def parse_patch_file_line_num(patch_content):
    # 正则表达式匹配模式
    diff_file_re = re.compile(r'^diff --git a/.* b/(.*)')
    hunk_header_re = re.compile(r'^@@ -(\d+),\d+ \+\d+,\d+ @@')

    files_hunks = {}
    current_file = None

    for line in patch_content.split('\n'):
        # 匹配文件路径
        file_match = diff_file_re.match(line)
        if file_match:
            current_file = file_match.group(1)
            if current_file not in files_hunks:
                files_hunks[current_file] = []
            continue

        # 匹配代码块的起始行号
        hunk_match = hunk_header_re.match(line)
        if hunk_match and current_file:
            start_line = int(hunk_match.group(1))
            files_hunks[current_file].append(start_line)

    return files_hunks


import re

def parse_file_line_info(content):
    file_info_re = re.compile(r'^(/.+?) line (\d+)~(\d+):')
    lines_re = re.compile(r'【(\d+)】')
    pattern = re.compile(r'The code snippet between (\d+)~(\d+) of (.*?) is following:')

    
    file_info = {}
    current_file = None

    for line in content.split('\n'):
        file_match = file_info_re.match(line)
        if file_match:
            file_path = file_match.group(1)
            start_line = int(file_match.group(2))
            end_line = int(file_match.group(3))
            current_file = {
                "file_path": file_path,
                "start_line": start_line,
                "end_line": end_line,
                "lines": list(range(start_line, end_line + 1))
            }
            file_path = file_path.strip()
            if file_path not in file_info:
                file_info[file_path] = []
            file_info[file_path].append(current_file)

        file_match = pattern.search(line)
        if file_match:
            start_line = int(file_match.group(1))
            end_line = int(file_match.group(2))
            file_path = file_match.group(3)
            current_file = {
                "file_path": file_path,
                "start_line": start_line,
                "end_line": end_line,
                "lines": list(range(start_line, end_line + 1))
            }
            file_path = file_path.strip()
            if file_path not in file_info:
                file_info[file_path] = []
            file_info[file_path].append(current_file)

        
    return file_info


ground_truth = {}

def compare(instance_id, base_dir):
    jsonList = swe_bench_lite 

    for item in jsonList:
        if item["instance_id"] != instance_id:
            continue
        patch_content = item["patch"]
        files = parse_patch_file_line_num(patch_content)

        ground_truth[instance_id] = []

        for file_path, lines in files.items():
            if file_path not in ground_truth[instance_id]:
                ground_truth[instance_id].append(file_path)
            print(f"File: {file_path}")
            print(f"Modified lines: {lines}")

    # 根据instance_id 打开对应的文件内容
    import os
    log_path = ""
    for i in range(1, 2):
        log_name = f"{instance_id}_{i}.txt"
        if log_name in os.listdir(base_dir):
            log_path = os.path.join(base_dir, log_name)
            print(log_path)
    file_info_result = {}
    print(log_path)
    if log_path == "":
        return False
    with open(log_path, 'r') as file:
        rawdata = file.read()
        rawdata = eval(rawdata)
        for item in rawdata:
            if item["agent"] == "searcher" and "content" in item:
                file_info = parse_file_line_info(item["content"])
                for file_path, infos in file_info.items():
                    if file_path not in file_info_result:
                        file_info_result[file_path] = infos
                    else:
                        file_info_result[file_path].extend(infos)
                    print(f"File: {file_path}")
                    for info in infos:
                        print(f"Lines: {info['lines']}")

    find_file = False
    for path, lines in files.items():
        for file_path, infos in file_info_result.items():
            # 收集所有的lines
            total_lines = []
            for info in infos:
                total_lines.extend(info['lines'])

            if path in file_path:
                find_file = True
                for line in lines:
                    if line not in total_lines:
                        print(f"===============Line {line} not found in file {file_path}")
                        print(instance_id, False)
                        return False
    if not find_file:
        print("===============File not found")
        print(instance_id, False)
        return False
    
    print(instance_id, True)
    return True

        
    
    # 看files更改的行数是否在searcher的文件中


file_not_found = set()
snippet_not_found = set()
def compare_searcher_final_result(instance_id, base_dir):
    global file_not_found, snippet_not_found
    jsonList = swe_bench_lite 


    for item in jsonList:
        if item["instance_id"] != instance_id:
            continue
        patch_content = item["patch"]
        files = parse_patch_file_line_num(patch_content)

        for file_path, lines in files.items():
            print(f"File: {file_path}")
            print(f"Modified lines: {lines}") 
     
    import os
    log_path = ""
    for i in range(1, 7):
        log_name = f"{instance_id}_{i}.txt"
        if log_name in os.listdir(base_dir):
            log_path = os.path.join(base_dir, log_name)
            print(log_path)
    file_info_result = {}
    print(log_path)
    if log_path == "":
        return False
    with open(log_path, 'r') as file:
        rawdata = file.read()
        rawdata = eval(rawdata)
        for item in rawdata:
            if item["agent"] == "manager" and "content" in item and "Your colleagues have retrieved the following code snippets related to the current problem for your reference:" in item["content"]:
                file_info = parse_file_line_info(item["content"])
                for file_path, infos in file_info.items():
                    if file_path not in file_info_result:
                        file_info_result[file_path] = infos
                    else:
                        file_info_result[file_path].extend(infos)
                    print(f"File: {file_path}")
                    for info in infos:
                        print(f"Lines: {info['lines']}")
                break
    
    # 看files更改的行数是否在searcher的文件中
    find_file = False
    for path, lines in files.items():
        for file_path, infos in file_info_result.items():
            # 收集所有的lines
            total_lines = []
            for info in infos:
                total_lines.extend(info['lines'])

            if path in file_path:
                find_file = True
                for line in lines:
                    if line not in total_lines:
                        print(f"===============Line {line} not found in file {file_path}")
                        print(instance_id, False)
                        snippet_not_found.add(instance_id)
                        return False
    if not find_file:
        print("===============File not found")
        print(instance_id, False)
        file_not_found.add(instance_id)
        return False
    
    print(instance_id, True)
    return True 
    

def merge_result(file_info_result):
    # 将所有文件的信息合并到一个字典中
    merged_file_info = {}
    for file_path, infos in file_info_result.items():
        merged_file_info[file_path] = []
        for info in infos:
            start = info.get('start_line')
            end = info.get('end_line')
            merged_file_info[file_path].append([start, end])

    return merged_file_info

def retrieve_golden_file_and_snippet(instance_id):
    for item in jsonList:
        if item["instance_id"] != instance_id:
            continue
        patch_content = item["patch"]
        files = parse_patch_file_line_num(patch_content)
        return files

        # for file_path, lines in files.items():
        #     print(f"File: {file_path}")
        #     print(f"Modified lines: {lines}") 

def retrieve_searcher_internal(instance_id, base_dir):
    import os
    log_path = ""
    for i in range(1, 10):
        # log_name = f"searcher_{instance_id}_{i}.txt"
        log_name = f"{instance_id}_{i}.txt"
        if log_name in os.listdir(base_dir):
            log_path = os.path.join(base_dir, log_name)
            # temp_log_path = os.path.join(base_dir, log_name)
            # with open(temp_log_path, 'r') as file:
            #     rawdata = file.read()
            #     rawdata = eval(rawdata)
            #     if rawdata[0]["agent"] == "searcher":
            #         log_path = temp_log_path

    file_info_result = {}
    if log_path == "":
        return None
    with open(log_path, 'r') as file:
        rawdata = file.read()
        rawdata = eval(rawdata)
        for item in rawdata:
            if item["agent"] == "searcher" and "content" in item:
                file_info = parse_file_line_info(item["content"])
                for file_path, infos in file_info.items():
                    if file_path not in file_info_result:
                        file_info_result[file_path] = infos
                    else:
                        file_info_result[file_path].extend(infos)
                    # print(f"File: {file_path}")
                    # for info in infos:
                    #     print(f"Lines: {info['lines']}")
    
    result = merge_result(file_info_result)
    return result

def retrieve_searcher_final(instance_id, base_dir):
    import os
    log_path = ""
    for i in range(1, 10):
        log_name = f"{instance_id}_{i}.txt"
        if log_name in os.listdir(base_dir):
            log_path = os.path.join(base_dir, log_name)
    file_info_result = {}
    if log_path == "":
        return None
    with open(log_path, 'r') as file:
        rawdata = file.read()
        rawdata = eval(rawdata)
        for item in rawdata:
            if item["agent"] == "manager" and "content" in item and "Your colleagues have retrieved the following code snippets related to the current problem for your reference:" in item["content"]:
                file_info = parse_file_line_info(item["content"])
                for file_path, infos in file_info.items():
                    if file_path not in file_info_result:
                        file_info_result[file_path] = infos
                    else:
                        file_info_result[file_path].extend(infos)
                return merge_result(file_info_result)
    return None

def retrieve_dynamic_internal(instance_id, base_dir):
    # 在最终的trace中，在expert中看到的所有的代码集合

    import os
    log_path = ""
    for i in range(1, 10):
        log_name = f"{instance_id}_{i}.txt"
        if log_name in os.listdir(base_dir):
            log_path = os.path.join(base_dir, log_name)

    file_info_result = {}
    if log_path == "":
        return None
    with open(log_path, 'r') as file:
        rawdata = file.read()
        rawdata = eval(rawdata)
        for item in rawdata:
            if item["agent"] == "expert" and "content" in item and "Your colleagues have retrieved the following code snippets related to the current problem for your reference:" not in item["content"]:
                file_info = parse_file_line_info(item["content"])
                for file_path, infos in file_info.items():
                    if file_path not in file_info_result:
                        file_info_result[file_path] = infos
                    else:
                        file_info_result[file_path].extend(infos)
                    # print(f"File: {file_path}")
                    # for info in infos:
                    #     print(f"Lines: {info['lines']}")
    
    result = merge_result(file_info_result)
    return result


def retrieve_final_patch(instance_id, base_dir):
    # 根据最终的trace，判断这个patch是dynamic还是static生成的
    # 实际解这个case用的方案，需要通过看这个log是以什么agent结束的，如果是以editor结束，那么就是plan b，否则就是plan a
    import os
    log_path = ""
    for i in range(1, 10):
        log_name = f"{instance_id}_{i}.txt"
        if log_name in os.listdir(base_dir):
            log_path = os.path.join(base_dir, log_name)
    if log_path == "":
        return None
    with open(log_path, 'r') as file:
        rawdata = file.read()
        rawdata = eval(rawdata) 
        d = rawdata[-1]
        if "editor" in d.get('agent'):
            return "static"
        else:
            # assert d.get('agent') == 'expert' or d.get('agent') == 'programmer'
            return "dynamic"

def file_snippet_in_golden(target_file_path, target_lines, result):
    # 判断lines是否在file_path中
    for file_path_internal, lines_internal in result.items(): # 对于已经找到的文件
        if target_file_path in file_path_internal: # 如果target_file_path正好是这个文件
            for line in target_lines: # 遍历lines，应该对所有的line都要找到
                found = False
                for line_internal in lines_internal:
                    scope = line_internal
                    if line >= scope[0] and line <= scope[1]: # 找到了，看下一个line
                        found = True
                        break
                if not found:
                    return 0
            return 1
    return 0



def golden_file_in_what(searcher_internal, searcher_final, dynamic_internal, golden_file_and_snippet):
    # 查看golden file是否在searcher和dynamic的结果中
    in_searcher_internal = 0
    in_searcher_final = 0
    in_dynamic_internal = 0
    for file_path, lines in golden_file_and_snippet.items():
        if searcher_internal is not None:
            for file_path_internal, lines_internal in searcher_internal.items():
                if file_path in file_path_internal:
                    in_searcher_internal = 1
        if searcher_final is not None:
            for file_path_internal, lines_internal in searcher_final.items():
                if file_path in file_path_internal:
                    in_searcher_final = 1       
        
        if dynamic_internal is not None:
            for file_path_internal, lines_internal in dynamic_internal.items():
                if file_path in file_path_internal:
                    in_dynamic_internal = 1
    return in_searcher_internal, in_searcher_final, in_dynamic_internal

def golden_snippet_in_what(searcher_internal, searcher_final, dynamic_internal, golden_file_and_snippet):
    # 查看golden file是否在searcher和dynamic的结果中
    in_searcher_internal = 1
    in_searcher_final = 1
    in_dynamic_internal = 1

    if searcher_internal is None or searcher_internal == {}:
        in_searcher_internal = 0
    else:
        for file_path, lines in golden_file_and_snippet.items():
            in_searcher_internal = file_snippet_in_golden(file_path, lines, searcher_internal)
            
    
    if searcher_final is None or searcher_final == {}:
        in_searcher_final = 0
    else:
        for file_path, lines in golden_file_and_snippet.items():
            in_searcher_final = file_snippet_in_golden(file_path, lines, searcher_final) 
    
    if dynamic_internal is None or dynamic_internal == {}:
        in_dynamic_internal = 0
    else:
        for file_path, lines in golden_file_and_snippet.items():
            in_dynamic_internal = file_snippet_in_golden(file_path, lines, dynamic_internal) 
        
    return in_searcher_internal, in_searcher_final, in_dynamic_internal


def file_precision(searcher_final, golden_file_and_snippet):
    # 看找文件的结果中文件的精度
    find = 0
    if searcher_final is None or searcher_final == {}:
        return 0
    for file_path, lines in golden_file_and_snippet.items(): 
        for file_path_internal, lines_internal in searcher_final.items():
            if file_path in file_path_internal:
                return 1 / len(searcher_final)
    return 0



import csv
def generate_csv_dict(data, filename, fieldnames):
    with open(filename, 'w', newline='') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)


if __name__ == '__main__':

    fieldnames = ["instance_id", "searcher_internal", "searcher_final", 
                  "dynamic_internal", "golden_file_snippet", 
                  "final_patch", "golden_file_in_searcher_internal", 
                  "golden_file_in_searcher_final", "golen_file_in_dynamic_internal",
                  "golden_snippet_in_searcher_internal", "golden_snippet_in_searcher_final",
                  "golden_snippet_in_dynamic_internal", "file_precision"]
    data = []
    base_dir = "/mnt/experiments/20241010_lite/log"
    result = []
    for item in jsonList:
        temp_map = {}
        id = item["instance_id"]
        print(id)
        temp_map["instance_id"] = id

        golden_file_and_snippet = retrieve_golden_file_and_snippet(id)
        temp_map["golden_file_snippet"] = str(golden_file_and_snippet)

        searcher_internal = retrieve_searcher_internal(id, base_dir)
        temp_map["searcher_internal"] = str(searcher_internal)

        searcher_final = retrieve_searcher_final(id, base_dir)
        temp_map["searcher_final"] = str(searcher_final)

        dynamic_internal = retrieve_dynamic_internal(id, base_dir)
        temp_map["dynamic_internal"] = str(dynamic_internal)

        #temp_map["final_patch"] = retrieve_final_patch(id, base_dir)


        temp_map["golden_file_in_searcher_internal"], temp_map["golden_file_in_searcher_final"], temp_map["golen_file_in_dynamic_internal"] = golden_file_in_what(searcher_internal, searcher_final, dynamic_internal, golden_file_and_snippet)

        temp_map["golden_snippet_in_searcher_internal"], temp_map["golden_snippet_in_searcher_final"], temp_map["golden_snippet_in_dynamic_internal"] = golden_snippet_in_what(searcher_internal, searcher_final, dynamic_internal, golden_file_and_snippet)

        temp_map["file_precision"] = file_precision(searcher_final, golden_file_and_snippet)

        if temp_map["golden_snippet_in_searcher_internal"] == 0:
            result.append(id)

        data.append(temp_map)

    generate_csv_dict(data, 'searcher_analysis_20240827.csv', fieldnames)




