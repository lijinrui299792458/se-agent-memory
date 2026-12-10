import subprocess
import os
import re
import enum
import difflib
import os
import json
from utils.fence import BASH_FENCE, DIFF_FENCE, HEAD, DIVIDER, UPDATED
import requests
import time
from pathlib import Path
import tempfile
from itertools import groupby
from .beautiful_print import border_print

TIME_OUT_LABEL = ' seconds. Partial output:'
class PLAN(enum.Enum):
    A=1
    B=2
    C=3

class RESULT(enum.Enum):
    SUCCEED=1
    FAILED=2

class APPROVAL(enum.Enum):
    APPROVE=1
    REJECT=2

class EDIT_DECISION(enum.Enum):
    EDIT=1
    TRANSFER=2
    ABANDON=3

separators = f"{HEAD}|{DIVIDER}|{UPDATED}"
missing_filename_err = f"Bad/missing filename. The filename must be alone on the line before the opening fence ${DIFF_FENCE[0]}"
split_re = re.compile(rf"^((?:{separators})[ ]*\n)", re.MULTILINE)

def extract_line_range(code_snippet):
    """
    Extract the line range from the code snippet.

    Parameters:
        code_snippet (str): The code snippet containing lines with 【line_number】 format.

    Returns:
        tuple: A tuple with the start and end line numbers.
    """
    lines = code_snippet.split('\n')
    line_numbers = []

    for line in lines:
        match = re.match(r'【(\d+)】', line)
        if match:
            line_numbers.append(int(match.group(1)))

    if line_numbers:
        start_line = min(line_numbers)
        end_line = max(line_numbers)
        return start_line, end_line
    return None, None


def remove_unfocus_hunk(diff, focus_codes):
    """
    Filter the hunks in the diff, removing those that do not overlap with the code snippet.

    Parameters:
        diff (str): The git diff as a string.
        code_snippet (str): The code snippet containing lines with 【line_number】 format.

    Returns:
        str: The filtered diff as a string.
    """
    start_line, end_line = extract_line_range(focus_codes)
    if start_line is None or end_line is None:
        return ""

    filtered_diff = []
    current_hunk = []
    in_hunk = False
    hunk_start = 0
    hunk_length = 0
    hunk_valid = False

    diff_lines = diff.split('\n')
    for line in diff_lines:
        if line.startswith('diff --git') or line.startswith('--- a/') or line.startswith('+++ b/'):
            # Add file info lines directly to the output
            if in_hunk and hunk_valid:
                filtered_diff.extend(current_hunk)
            in_hunk = False
            filtered_diff.append(line)
        elif line.startswith('@@ '):
            # Check the previous hunk
            if in_hunk and hunk_valid:
                filtered_diff.extend(current_hunk)

            # Reset for a new hunk
            current_hunk = [line]
            in_hunk = True
            hunk_valid = False

            # Extract hunk starting line number and range
            match = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', line)
            if match:
                hunk_start = int(match.group(1))
                hunk_length = int(match.group(2)) if match.group(2) else 1

                # Check if the hunk overlaps the given range
                hunk_end = hunk_start + hunk_length - 1
                if not (hunk_end < start_line or hunk_start > end_line):
                    hunk_valid = True
        elif in_hunk:
            current_hunk.append(line)

    # Add the last hunk if valid
    if in_hunk and hunk_valid:
        filtered_diff.extend(current_hunk)

    return '\n'.join(filtered_diff)

def remove_patches_to_tests(model_patch):
    """
    Remove any changes to the tests directory from the provided patch.
    This is to ensure that the model_patch does not disturb the repo's
    tests when doing acceptance testing with the `test_patch`.
    """
    lines = model_patch.splitlines(keepends=True)
    filtered_lines = []
    is_tests = False

    for line in lines:
        if line.startswith("diff --git a/"):
            pieces = line.split()
            to = pieces[-1]
            if to.startswith("b/") and any(
                x in to for x in [
                    "/test/", "/tests/", "/testing/", "/test_",
                    ".tests.", ".test.", "_test_", "_tests_", "_test.", "_tests.", ".spec.ts",
                    "/tox.ini", "/Cargo.lock", "/package.json", "/package-lock.json", "/pom.xml",
                ]
            ):
                is_tests = True
            else:
                is_tests = False

        if not is_tests:
            filtered_lines.append(line)

    return "".join(filtered_lines)

def warp_patch(patch):
    res = ''
    res += patch["filename"] + '\n'
    res += "HEAD" + '\n'  # Assuming "HEAD" is a placeholder or constant
    res += patch["originalText"] + '\n'
    res += "DIVIDER" + '\n'  # Assuming "DIVIDER" is a placeholder or constant
    res += patch["updatedText"] + '\n'
    res += "UPDATED"  # Assuming "UPDATED" is a placeholder or constant
    return res


def get_hunk_contents(parsed_diff):
    result = ""
    for file_path in parsed_diff:
        with open(file_path, 'r') as file:
            file_content = file.readlines()
        
        if not file_content:
            continue

        hunks_content = []
        for hunk in parsed_diff[file_path]:
            hunk_lines = file_content[hunk['start'] - 1:hunk['end']]
            hunk_lines_with_num = [f"【{hunk['start'] + index}】{line.strip()}" for index, line in enumerate(hunk_lines)]
            hunks_content.append('\n'.join(hunk_lines_with_num))
        
        result = f"{file_path}:\n" + "\n".join(hunks_content) + '\n'
    return result

def patch_to_linenumbers(patch):
    lines = patch.split('\n')
    
    cur_filename_a = None
    cur_filename_b = None
    
    hunk_header_re = re.compile(r'@@ -(\d+),(\d+) \+(\d+),(\d+) @@')
    
    filename_re_a = re.compile(r'--- a/([\w/.\-_]+)')
    filename_re_b = re.compile(r'\+\+\+ b/([\w/.\-_]+)')
    
    res = []
    
    for line in lines:    
        if line.startswith('--- a/'):
            filename_match = filename_re_a.match(line)
            cur_filename_a = filename_match.group(1)
        elif line.startswith('+++ b/'):
            filename_match = filename_re_b.match(line)
            cur_filename_b = filename_match.group(1)
        
        hunk_header_match = hunk_header_re.match(line)
        
        if hunk_header_match:
            before_line_start = int(hunk_header_match.group(1))
            before_line_count = int(hunk_header_match.group(2))
            if before_line_count == 0 and before_line_start == 0:
                cur_filename_a = None # file does not exist before patching
            after_line_start = int(hunk_header_match.group(3))
            after_line_count = int(hunk_header_match.group(4))

            res.append({
                'filename_a': cur_filename_a,
                'filename_b': cur_filename_b,
                'before_line_start': before_line_start,
                'before_line_count': before_line_count,
                'after_line_start': after_line_start,
                'after_line_count': after_line_count,
            })
    
    return res

def save_patches(instance_id, patches_path, patches):
    trial_index = 1

    # 获取一个唯一的文件名
    def get_unique_filename(patches_path, trial_index):
        filename = f"{instance_id}_{trial_index}.patch"
        #while os.path.exists(os.path.join(patches_path, filename)):
        #    trial_index += 1
        #    filename = f"{instance_id}_{trial_index}.patch"
        return filename

    patch_file = get_unique_filename(patches_path, trial_index)

    clean_patch = patches #remove_patches_to_tests(patches)
    # 写入文件
    with open(os.path.join(patches_path, patch_file), 'w') as file:
        file.write(clean_patch)

    print(f"Patches saved in {patches_path}/{patch_file}")
    print(clean_patch)
    return f"{patches_path}/{patch_file}"

def retrieve_searcher_final(instance_id, base_dir):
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
        for item in rawdata:
            if item["agent"] == "manager" and "content" in item and "Your colleagues have retrieved the following code snippets related to the current problem for your reference:" in item["content"]:
                result = "\n".join(item["content"].split('\n')[1:])
                assert result != ''
                assert result != None
                return result
    print(instance_id)
    return ""

def extract_diffs(text):
    pattern = rf'{DIFF_FENCE[0]}([\s\S]*?){DIFF_FENCE[1]}'
    matches = re.findall(pattern, text)
    diffs = ''
    if len(matches) > 0:
        diffs = '\n'.join(matches)
    return diffs

def extract_commands(text):
    pattern = rf'{BASH_FENCE[0]}([\s\S]*?){BASH_FENCE[1]}'
    matches = re.findall(pattern, text)
    command_text = ''
    if len(matches) > 0:
        command_text = matches[0]

    commands = []
    if command_text:
        commands = list(filter(None, command_text.split('\n')))
    return commands

def extract_plan(text):
    match = re.search(r"###\s*result\s*:?\s*([\s\S]*?plan\s+\w+)", text, re.IGNORECASE)
    
    if match:
        plan = match.group(1)
        print(plan)
        if plan.lower() in {'plan a', 'plana', 'plan  a'}:
            return PLAN.A
        elif plan.lower() in {'plan b', 'planb', 'plan  b'}:
            return PLAN.B
        elif plan.lower() in {'plan c', 'planc', 'plan  c'}:
            return PLAN.C
        else:
            return None
    else:
        return None

# def extract_codes(text):
#     # 首先检查是否存在'### Result:'部分
#     if re.search(r'###\s*Result:', text, re.IGNORECASE):
#         pattern = re.compile(r'(\S+)\s+(\d+)~(\d+)\s*#\s*(.+)')
    
#         # 使用findall方法找到所有匹配的部分
#         matches = pattern.findall(text)
#         # 如果有找到匹配的数据
#         if matches:
#             # 创建一个列表来存储找到的代码片段的信息
#             code_snippets = []

#             # 将每个匹配的结果创建为一个对象，然后添加到列表中
#             for match in matches:
#                 file_path, start_line, end_line, description = match
#                 snippet_info = {
#                     "file_path": file_path,
#                     "start_line": int(start_line),
#                     "end_line": int(end_line),
#                     "description": description.strip() 
#                 }
#                 code_snippets.append(snippet_info)

#             for snippet in code_snippets:
#                 print(snippet)
#             return code_snippets
#         else:
#             return None
#     else:
#         return None

def is_integer(s):
    try:
        int(s)  # 尝试将字符串转换为整数
        return True  # 转换成功，s是一个整数字符串
    except ValueError:  # 转换失败，s不是一个整数字符串
        return False

def extract_edit_codes(text):
    if ("### Result" in text) and ("### Thought" in text):
        text = text.split("### Thought")[-1].split("### Result")[0]
    else:
        return None, None
    result = None
    match = re.search(r"###\s*result:\s*(success|succeed|successfully|successful|failed|fail|failure)", text, re.IGNORECASE)
    if match:
        result = match.group(1)
        if result.lower() in {'succeed', 'successful', 'success', 'successfully'}:
            result = RESULT.SUCCEED
        elif result.lower()in {'failed', 'fail', 'failure'}:
            result = RESULT.FAILED
    code_snippets = []
    snippets_lines = text.splitlines()
    for line in snippets_lines:
        line = line.strip(':')
        if line.startswith('*'):
            snippet_info = {}
            tokens = line.strip('*').split()
            print("token-:", tokens)
            for token in tokens:
                if (token.count('/') >= 2): # 判断是否是一个路径
                    snippet_info["file_path"] = token.strip('\'').strip('`').strip('‘')
                elif '~' in token:
                    snippet_info["start_line_str"] = token.split('~')[0].strip()
                    snippet_info["end_line_str"] = token.split('~')[1].strip()
                    snippet_info["start_line"] = max(int(token.split('~')[0].strip()) - 1, 1)
                    snippet_info["end_line"] = int(token.split('~')[1].strip()) + 1
                elif is_integer(token):
                    snippet_info["start_line_str"] = token
                    snippet_info["end_line_str"] = token
                    snippet_info["start_line"] = max(int(token) - 1, 1)
                    snippet_info["end_line"] = int(token) + 1
                else:
                    snippet_info["symbol_name"] = token.strip().strip('\'').strip('`').strip('‘')
            code_snippets.append(snippet_info)
    if len(code_snippets) != 0:
        plan_lines = text.splitlines()
        for code_snippet in code_snippets:
            edit_method = ""
            in_edit_method = False
            for line in plan_lines:
                if line.startswith('*') and (code_snippet["symbol_name"] in line) and (code_snippet["file_path"] in line) and (code_snippet["start_line_str"] in line) and (code_snippet["end_line_str"] in line) and not in_edit_method:
                    in_edit_method = True
                    continue
                # 下一个修改点
                if line.startswith('*') and (code_snippet["start_line_str"] not in line) and (code_snippet["end_line_str"] not in line) and in_edit_method:
                    in_edit_method = False
                    break
                # 结束
                if ('###' in line) and in_edit_method:
                    in_edit_method = False
                    break
                if in_edit_method:
                    if "EditType" in line:
                        continue
                    edit_method += line + '\n'
                    continue
            code_snippet["edit_method"] = edit_method.strip().replace('- HowtoEdit:', '').strip()
    if len(code_snippets) == 0:
        return result, None
    else:
        remove_empty_snippets = [x for x in code_snippets if ('no change' not in x["edit_method"].lower())]
        return result, remove_empty_snippets

def update_snippets(snippet_list, new_snippets_list):
    updated_snippets = snippet_list + new_snippets_list
    # 按文件路径和开始行顺序排列
    sorted_snippets = sorted(updated_snippets, key=lambda x: (x['file_path'], x['start_line']))

    merged_snippets = []
    for file_path, group in groupby(sorted_snippets, key=lambda x: x['file_path']):
        if ("/test/" in file_path 
            or "/tests/" in file_path 
            or "/testing/" in file_path
            or "/test_" in file_path 
            or "/tox.ini" in file_path):
            continue
        
        group = list(group)  # 将group转化为列表
        
        # 合并片段逻辑
        current_merged = group[0]
        for snippet in group[1:]:
            # 如果当前片段的终止行和下一个片段的起始行相连或者重叠，就把两个片段合并起来
            if snippet['start_line'] <= current_merged['end_line'] + 10:
                current_merged['end_line'] = max(current_merged['end_line'], snippet['end_line'])
            else:
                merged_snippets.append(current_merged)
                current_merged = snippet
        
        merged_snippets.append(current_merged)
    merged_snippets.reverse()
    return merged_snippets



def extract_thought_codes(text):
    result = None
    match = re.search(r"###\s*result:\s*(success|succeed|successfully|successful|failed|fail|failure)", text, re.IGNORECASE)
    if match:
        result = match.group(1)
        if result.lower() in {'succeed', 'successful', 'success', 'successfully'}:
            result = RESULT.SUCCEED
        elif result.lower()in {'failed', 'fail', 'failure'}:
            result = RESULT.FAILED

    if len(text) > 1:
#        code_snippet_pattern = re.compile(r'\*\s+(\S+)\s+(\S+)\s+(\d+)~(\d+)\s+(Level-\w+)', re.IGNORECASE)
        code_snippet_pattern = re.compile(r'\*\s+(\S+)\s+(\S+)\s+(\d+)~(\d+)', re.IGNORECASE)
        matched_snippets = code_snippet_pattern.findall(text)
        if matched_snippets:
            # 创建一个列表来存储找到的代码片段的信息
            code_snippets = []
            # 将每个匹配的结果创建为一个对象，然后添加到列表中
            for match in matched_snippets:
#                symbol_name, file_path, start_line, end_line, level = match
                symbol_name, file_path, start_line, end_line = match
                snippet_info = {
                    "symbol_name": symbol_name,
                    "file_path": file_path,
                    "start_line": int(start_line),
                    "end_line": int(end_line),
#                    "level": level.upper().replace("LEVEL-", '')
                }
                code_snippets.append(snippet_info)
            snippet_str_list = ["Thought code snippet:"]
            for snippet in code_snippets:
                snippet_str_list.append(json.dumps(snippet, indent=4))
            print("\n".join(snippet_str_list))
            return result, code_snippets
        else:
            return result, None
    else:
        return result, None

def extract_codes(text):
    # 首先检查是否存在'### Result:'部分
    if re.search(r'###\s*Result:', text, re.IGNORECASE):
        pattern = re.compile(r'(\S+)\s+(\d+)~(\d+)')
    
        # 使用findall方法找到所有匹配的部分
        matches = pattern.findall(text)
        # 如果有找到匹配的数据
        if matches:
            # 创建一个列表来存储找到的代码片段的信息
            code_snippets = []

            # 将每个匹配的结果创建为一个对象，然后添加到列表中
            for match in matches:
                file_path, start_line, end_line = match
                snippet_info = {
                    "file_path": file_path,
                    "start_line": int(start_line),
                    "end_line": int(end_line),
                }
                code_snippets.append(snippet_info)
            snippet_str = "Result code snippet:\n"
            for snippet in code_snippets:
                snippet_str += snippet + "\n"
            print(snippet_str)
            return code_snippets
        else:
            return None
    else:
        return None

def extract_edit_decision(text):
    match = re.search(r"###\s*action:\s*(edit|edited|transfer|transit|abandon|discard|reject)", text, re.IGNORECASE)

    if match:
        result = match.group(1)
        if result.lower() in {'edit', 'edited'}:
            return EDIT_DECISION.EDIT
        elif result.lower()in {'reject', 'abandon', 'discard'}:
            return EDIT_DECISION.ABANDON
        elif result.lower()in {'transfer', 'transit'}:
            return EDIT_DECISION.TRANSFER
        else:
            return None
    else:
        return None

def extract_result(text):
    match = re.search(r"###\s*result:\s*(success|succeed|successfully|successful|failed|fail|failure)", text, re.IGNORECASE)

    if match:
        result = match.group(1)
        if result.lower() in {'succeed', 'successful', 'success', 'successfully'}:
            return RESULT.SUCCEED
        elif result.lower()in {'failed', 'fail', 'failure'}:
            return RESULT.FAILED
        else:
            return None
    else:
        return None

def extract_approval(text):
    match = re.search(r"###\s*result:\s*(approve|approvement|reject)", text, re.IGNORECASE)

    if match:
        result = match.group(1)
        if result.lower() in {'approve', 'approvement'}:
            return APPROVAL.APPROVE
        elif result.lower()in {'reject'}:
            return APPROVAL.REJECT
        else:
            return None
    else:
        return None

def extract_reproduce_judger_result(text):
    match = re.search(r"###\s*result:\s*(True|False)", text, re.IGNORECASE)

    if match:
        result = match.group(1)
        if result.lower() == 'true':
            return True
        elif result.lower() == 'false':
            return False
        else:
            return None
    else:
        return None

def extract_patch_num(text):
    # 定义正则表达式来匹配 `### Result: patch num`
    pattern = r"###\s*result:\s*patch\s*(\d+)"
    
    # 使用正则表达式查找匹配
    match = re.search(pattern, text, re.IGNORECASE)
    
    if match:
        # 如果找到匹配，返回num这个数字
        return int(match.group(1))
    else:
        # 如果没有找到匹配，返回 None 或者其他适当的值
        pattern = r"###\s*result:\s*(none)\s*"
        match = re.search(pattern, text, re.IGNORECASE)
        print("Reject Reason-", text)
        if match:
            return -1
        else:
            return None
        
def extract_plan_num(text):
    # 定义正则表达式来匹配 `### Result: patch num`
    pattern = r"###\s*result:\s*plan\s*(\d+)"
    
    # 使用正则表达式查找匹配
    match = re.search(pattern, text, re.IGNORECASE)
    
    if match:
        # 如果找到匹配，返回num这个数字
        return int(match.group(1))
    else:
        # 如果没有找到匹配，返回 None 或者其他适当的值
        return None

def extract_edit_patch_num(text):
    # 定义正则表达式来匹配 `### Result: patch num`
    pattern = r"###\s*result:\s*patch\s*(\d+)"
    
    # 使用正则表达式查找匹配
    match = re.search(pattern, text, re.IGNORECASE)
    
    if match:
        # 如果找到匹配，返回num这个数字
        return int(match.group(1))
    else:
        # 如果没有找到匹配，返回 None 或者其他适当的值
        pattern = r"###\s*result:\s*(none)\s*"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return -1
        else:
            return None
 

def extract_edit_plan_num(text):
    # 定义正则表达式来匹配 `### Result: plan num`
    pattern = r"###\s*result:\s*plan\s*(\d+)"
    
    # 使用正则表达式查找匹配
    match = re.search(pattern, text, re.IGNORECASE)
    
    if match:
        # 如果找到匹配，返回num这个数字
        return int(match.group(1))
    else:
        # 如果没有找到匹配，返回 None 或者其他适当的值
        pattern = r"###\s*result:\s*(none)\s*"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return -1
        else:
            return None

def append_trajectory(trajectory, messages, agent: str):
    # 对于messages中的每个message，添加一个agent字段
    for message in messages:
        message['agent'] = agent.lower()
        trajectory.append(message)

def save_trajectory(instance_id, traj_dir, trajectory):
    # 获取一个唯一的文件名
    trial_index = 1
    def get_unique_filename(traj_dir, trial_index):
        filename = f"{instance_id}_{trial_index}.json"
        #while os.path.exists(os.path.join(traj_dir, filename)):
        #    trial_index += 1
        #    filename = f"{instance_id}_{trial_index}.json"
        return filename
    
    traj_file = get_unique_filename(traj_dir, trial_index)
    with open(os.path.join(traj_dir, traj_file), 'w', encoding='utf-8') as file:
        json.dump(trajectory, file, indent=4, sort_keys=False, ensure_ascii=False)

def save_diff_description(text):
    temp_dir = "/tmp/patch"
    os.makedirs(temp_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w+', dir=temp_dir, delete=False) as temp_file:
        temp_file.write(text)
        temp_file_path = temp_file.name
        os.chmod(temp_file_path, 0o666)
    return temp_file_path
