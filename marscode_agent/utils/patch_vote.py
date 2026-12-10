import ast
import copy
import logging
import os
import re
import subprocess
import uuid
import io
import re
import tokenize
from collections import Counter, OrderedDict
from utils.llm import get_llm_response
from utils.agent_util import extract_patch_num, extract_plan_num

USE_MODEL_TO_VOTE = True

def load_jsonl(filepath):
    """
    Load a JSONL file from the given filepath.

    Arguments:
    filepath -- the path to the JSONL file to load

    Returns:
    A list of dictionaries representing the data in each line of the JSONL file.
    """
    with open(filepath, "r") as file:
        return [json.loads(line) for line in file]


def remove_empty_lines(code: str) -> str:
    # Split the code into lines
    lines = code.splitlines()
    # Remove empty lines
    filtered_lines = [line for line in lines if line.strip() != ""]
    return "\n".join(filtered_lines)


def fake_git_repo(repo_playground, file_path, old_content, new_content) -> str:
    """create a fake git repo to obtain git diff format"""

    # Generate a temperary folder and add uuid to avoid collision
    repo_playground = os.path.join(repo_playground, str(uuid.uuid4()))

    # assert playground doesn't exist
    assert not os.path.exists(repo_playground), f"{repo_playground} already exists"
    print("os.path.exists(repo_playground), ", os.path.exists(repo_playground))
    # create playground
    os.makedirs(repo_playground)

    # create a fake git repo
    subprocess.run(f"cd {repo_playground} && git init", shell=True)

    # create a file
    subprocess.run(
        f"mkdir -p {repo_playground}/{os.path.dirname(file_path)}", shell=True
    )

    with open(f"{repo_playground}/{file_path}", "w") as f:
        f.write(old_content)

    # add file to git
    subprocess.run(
        f"cd {repo_playground} && git add {file_path} && git commit -m 'initial commit'",
        shell=True,
    )

    # edit file
    with open(f"{repo_playground}/{file_path}", "w") as f:
        f.write(new_content)

    # get git diff
    o = subprocess.run(
        f"cd {repo_playground} && git diff {file_path}", shell=True, capture_output=True
    )

    s = o.stdout.decode("utf-8")

    # remove playground
    subprocess.run(f"rm -rf {repo_playground}", shell=True)

    return s


def fake_git_apply(repo_playground, file_path, old_content, patch) -> str:
    """create a fake git repo to obtain new file content"""

    # Generate a temperary folder and add uuid to avoid collision
    repo_playground = os.path.join(repo_playground, str(uuid.uuid4()))
    
    print('os.path.exists(repo_playground): ', os.path.exists(repo_playground))
    # assert playground doesn't exist
    assert not os.path.exists(repo_playground), f"{repo_playground} already exists"

    # create playground
    os.makedirs(repo_playground)

    # create a fake git repo
    subprocess.run(f"cd {repo_playground} && git init", shell=True)

    # create a file
    subprocess.run(
        f"mkdir -p {repo_playground}/{os.path.dirname(file_path)}", shell=True
    )

    with open(f"{repo_playground}/{file_path}", "w") as f:
        f.write(old_content)

    # add file to git
    subprocess.run(
        f"cd {repo_playground} && git add {file_path} && git commit -m 'initial commit'",
        shell=True,
    )

    # apply patch file
    patch_file = f"{str(uuid.uuid4())}.patch"
    with open(f"{repo_playground}/{patch_file}", "w") as f:
        f.write(patch)
    o = subprocess.run(
        f"cd {repo_playground} && git apply --whitespace=nowarn {patch_file}",
        shell=True,
        capture_output=True,
    )
    if o.stderr.decode("utf-8"):
        print("stderr> ", o.stderr.decode("utf-8"))
        # TODO: This rarely happen but the patch should be valid, needs to look into it

        with open(f"{repo_playground}/{file_path}", "w") as f:
            f.write(old_content + "\n")

        o = subprocess.run(
            f"cd {repo_playground} && git apply --whitespace=nowarn {patch_file}",
            shell=True,
            capture_output=True,
        )

        #if o.stderr.decode("utf-8"):
        #    print("stderr> ", o.stderr.decode("utf-8"))
        #    return None

    # get git diff
    o = subprocess.run(
        f"cd {repo_playground} && cat {file_path}", shell=True, capture_output=True
    )

    s = o.stdout.decode("utf-8")

    # remove playground
    subprocess.run(f"rm -rf {repo_playground}", shell=True)
    return s


def get_functions(tree):
    """Get a set of function and method names from the AST tree."""
    functions = {}

    class FunctionVisitor(ast.NodeVisitor):
        def __init__(self):
            self.parents = []

        def visit(self, node):
            self.parents.append(node)
            super().visit(node)
            self.parents.pop()

        def visit_FunctionDef(self, node):
            if not any(isinstance(parent, ast.ClassDef) for parent in self.parents):
                functions[node.name] = ast.unparse(node)
            self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node):
            if not any(isinstance(parent, ast.ClassDef) for parent in self.parents):
                functions[node.name] = ast.unparse(node)
            self.generic_visit(node)

    class ClassVisitor(ast.NodeVisitor):
        def visit_ClassDef(self, node):
            class_name = node.name
            for body_item in node.body:
                if isinstance(body_item, ast.FunctionDef) or isinstance(
                    body_item, ast.AsyncFunctionDef
                ):
                    functions[f"{class_name}.{body_item.name}"] = ast.unparse(body_item)
            self.generic_visit(node)

    FunctionVisitor().visit(tree)
    ClassVisitor().visit(tree)
    return functions


def is_just_new_function(code1, code2):
    tree1 = ast.parse(code1)
    tree2 = ast.parse(code2)

    functions1 = get_functions(tree1)
    functions2 = get_functions(tree2)

    # The new functions in the second code
    if len(set(list(functions1.keys())) - set(list(functions2.keys()))) > 0:
        # removes functions
        return False

    for func in functions1:
        if functions1[func] != functions2[func]:
            # modifies existing functions
            return False

    if len(set(list(functions2.keys())) - set(list(functions1.keys()))) > 0:
        return True

    # modifying global stuff is okay, because its actually same as functions almost.

    return False


def remove_comments_and_docstrings(source):
    io_obj = io.StringIO(source)
    out = ""
    prev_toktype = tokenize.INDENT
    last_lineno = -1
    last_col = 0
    for tok in tokenize.generate_tokens(io_obj.readline):
        token_type = tok[0]
        token_string = tok[1]
        start_line, start_col = tok[2]
        end_line, end_col = tok[3]
        ltext = tok[4]
        if start_line > last_lineno:
            last_col = 0
        if start_col > last_col:
            out += " " * (start_col - last_col)
        if token_type == tokenize.COMMENT:
            pass
        elif token_type == tokenize.STRING:
            if prev_toktype != tokenize.INDENT:
                if prev_toktype != tokenize.NEWLINE:
                    if start_col > 0:
                        out += token_string
        else:
            out += token_string
        prev_toktype = token_type
        last_col = end_col
        last_lineno = end_line
    out = "\n".join(l for l in out.splitlines() if l.strip())
    return out


def normalize_patch(instance_id, patch: str, original_file_content: str) -> str:
    "Remove edits to trailing spaces and comments in the patch."
    if not patch.strip():
        return ""
    # Extract info.
    file_changes = parse_patch(patch)

    edited_file = file_changes[0]["file"]
    old_content = original_file_content
    # Get new file
    current_file_path = os.path.abspath(__file__) 
    current_directory = os.path.dirname(current_file_path)
    repo_playground =  current_directory + '/../../playground/' +  instance_id

    new_content = fake_git_apply(repo_playground, edited_file, old_content, patch)
    if new_content is None:
        # Error during applying diff
        # print("ERROR in applying patch")
        return patch

    # Normalize file contents
    def normalize_code(code):
        try:
            node = ast.parse(code)
            return ast.unparse(node)
        except:
            return code

    old_content = normalize_code(old_content)
    new_content = normalize_code(new_content)

    try:
        remove_docstring_old_content = remove_comments_and_docstrings(old_content)
        ast.parse(remove_docstring_old_content)  # check
        remove_docstring_new_content = remove_comments_and_docstrings(new_content)
        ast.parse(remove_docstring_new_content)  # check
    except:
        # when does this exception happen?
        # when the code has some class or function with empty docstring (thats valid python code)
        # but removing it is not, to be save we just use the original.
        remove_docstring_old_content = old_content
        remove_docstring_new_content = new_content

    diff = fake_git_repo(
        repo_playground,
        edited_file,
        remove_docstring_old_content,
        remove_docstring_new_content,
    )

    if is_just_new_function(remove_docstring_old_content, remove_docstring_new_content):
        # modify the diff to ignore context.
        new_diff = []
        for line in diff.splitlines():
            if line.startswith("-") or line.startswith("+"):
                new_diff.append(line)
        diff = "\n".join(new_diff)

    # Note that the normalized diff may not be applied to the original file.
    return diff

def model_select_planned_editing(edit_method, responsible_symbol, static_candidates, sample = 10):
    candidate_patches_str = ""
    number = 0
    patch_list = []
    for patch, _ in static_candidates:
        candidate_patches_str += f"\n[Patch {number}]: \n{patch}\n"
        candidate_patches_str += "=" * 100
        patch_list.append(patch)
        number += 1

    # 调用模型找出最优补丁
    prompt = f'''
You are a professional software engineer with expertise in resolving software issues.
Your colleagues have proposed their own patch to the same editing requirements. Your task is to analyze the editing requirements and the patch, to select the *ONE* that is best suits the editing requirements from these candidate patches.
If you find the best suits patch and grammatically correct, you should return your answer as following format:
### Explanation: According to the editing requirements and candidate patches, I choose.... 
### Result: Patch X

If you think that all candidate patches do not meet the editing requirements, You should return your answer as following format:
### Explanation: According to the editing requirements and candidate patches, I believe all patches can not meet editing requirements ...
### Result: None

[EDITING REQUIREMENTS]
{edit_method}
[RELATED CODE]
{responsible_symbol}
[CANDIDATE PATCHES]
{candidate_patches_str}
[RESPONSE]
    '''
    messages = [{"role": "user", "content": prompt}]
    print("model voting prompt - ", prompt)

    response_list, usage = get_llm_response('gpt-4o-2024-05-13', messages, 0.0, n=sample)

    vote_list = []
    for response in response_list:
        res = extract_patch_num(response)
        if res != None:
            vote_list.append(res)
            print("Select Result: ", res)
        else:
            print("Select Result: ", "None")

    counter = Counter(vote_list)
    most_common_index, count = counter.most_common(1)[0]
    print("vote list: ", vote_list, "\nfinal vote for: ", most_common_index, "\nmax votes: ", count)
    if most_common_index == -1:
        return None, -1
    return patch_list[most_common_index], most_common_index


def model_select_plan_without_voting(issue, responsible_symbol, reference_symbols, static_candidates, sample = 5):
    candidate_patches_str = ""
    number = 0
    patch_list = []
    for patch_tuple in static_candidates:
        candidate_patches_str += f"\n[Plan {number}]: \n{patch_tuple[0]}\n"
        candidate_patches_str += "=" * 100
        patch_list.append(patch_tuple)
        number += 1
    reference_symbols_str = '\n'.join(reference_symbols)
    # 调用模型找出最优补丁
    prompt = f'''
You are a professional software engineer with expertise in resolving software issues.
Your colleagues have proposed their own code edit plan to the same software engineering issue. Your task is to analyze the issue and the code, to select the *ONE* that is most likely to solve the issue from these candidate plan.
You should return your answer as following format:
### Explanation: According to the issue description and candidate plan, .... 
### Result: plan X

[REFERENCE CODE] cannot be edited, only the code in [RESPONSIBLE CODE] can be edited.
If the plan is to edit any code other than [RESPONSIBLE CODE], exclude it directly!
If the plan is an edit of [REFERENCE CODE], it shall be excluded regardless of whether it is correct or not!

[ISSUE DESCRIPTION]:
{issue}

[RESPONSIBLE CODE]:
{responsible_symbol}

[REFERENCE CODE]:
{reference_symbols_str}

[CANDIDATE PLAN]:
{candidate_patches_str}

[RESPONSE]:
'''
    messages = [{"role": "user", "content": prompt}]
    print("model voting prompt - ", prompt)

    response_list, usage = get_llm_response('', messages, 0.0, sample)

    vote_list = []
    for response in response_list:
        res = extract_plan_num(response)
        if res != None and res >= 0 and res < len(patch_list):
            vote_list.append(res)
            print("Select Result: ", res)
        else:
            print("Select Result: ", "None")

    counter = Counter(vote_list)
    most_common_index, count = counter.most_common(1)[0]
    print("vote list: ", vote_list, "\nfinal vote for: ", most_common_index, "\nmax votes: ", count)
    return patch_list[most_common_index]

def majority_voting(instance_id, issue, candidates, dynamic_generate_patch=None):
    if len(candidates) == 0:
        return "", ""
    # 初始化计数器和首次出现索引字典
    vote = Counter()
    first_appear_idx = {}

    # 遍历每个补丁，进行计数并记录首次出现索引
    for i, (raw_patch, normalized_patch) in enumerate(candidates):
        # 只考虑非空的规范化补丁
        if normalized_patch.strip():
            vote[normalized_patch] += 1
            if normalized_patch not in first_appear_idx:
                first_appear_idx[normalized_patch] = i
    # 如果没有有效的规范化补丁就直接返回空字符串
    if not vote:
        return "", ""

    # 找出得票最多的规范化补丁
    best_normalized_patch = max(vote, key=lambda x: (vote[x], -first_appear_idx[x]))
    print(f"instance_id: {instance_id}", "\nmax_vote: ", vote[best_normalized_patch], "\ntotal_candidate", len(candidates))
    for patch, count in vote.items():
        print(f"Normalized Patch\n: '{patch}'\nVotes-: {count}")
    # 返回对应的最初的原始补丁
    print("total condidates: ", len(candidates))

    # 找出得票最多的规范化补丁的票数
    max_vote_count = max(vote.values())
    # 统计具有最大票数的规范化补丁数量
    max_vote_patches = [patch for patch, count in vote.items() if count == max_vote_count]
    # 打印票数分布
    for raw_patch, normalized_patch in candidates:
        print("normalized_patch: ", normalized_patch)
        print("raw_patch: ", raw_patch)
    
    candidate_patch = ""
    for raw_patch, normalized_patch in candidates:
        if normalized_patch == best_normalized_patch:
            candidate_patch = raw_patch
            break
    
    if USE_MODEL_TO_VOTE:
        best_normalized_patch_from_model, is_dynamic = model_voting(issue, vote, dynamic_generate_patch)
        if is_dynamic:
            print(f"instance_id: {instance_id} - model thinks dynamic patch can solve the issue")
            return best_normalized_patch_from_model, candidate_patch
        
        if best_normalized_patch_from_model == "":
            print(f"instance_id: {instance_id} - model thinks no patch can solve the issue")
            return "", candidate_patch
        else:
            for raw_patch, normalized_patch in candidates:
                if normalized_patch == best_normalized_patch_from_model:
                    print(f"instance_id: {instance_id} - model thinks existing patch can solve the issue")
                    return raw_patch, candidate_patch
    else: # 不走模型判断，直接用多数表决结果
        if len(max_vote_patches) == 1: # 投票正常，返回
            print(f"instance_id: {instance_id} - voting detected, single patch with max votes.")
            return candidate_patch, candidate_patch
        elif len(max_vote_patches) > 1: # 如果存在多个具有最大票数的补丁，则表示投票无效，返回空字符串
            print(f"instance_id: {instance_id} - Invalid voting detected, multiple patches with max votes.")
            return "", candidate_patch
        
    # 如果找不到对应的原始补丁（理论上不应发生），返回空字符串
    return "", candidate_patch

def model_select_without_voting(issue, related_code, static_candidates, sample = 10, dynamic_generate_patch=None):
    candidate_patches_str = ""
    number = 0
    patch_list = []
    for patch, _ in static_candidates:
        candidate_patches_str += f"\n[Patch {number}]: \n{patch}\n"
        candidate_patches_str += "=" * 100
        patch_list.append(patch)
        number += 1
    if dynamic_generate_patch:
        candidate_patches_str += f"\n[Patch {number}]: \n{dynamic_generate_patch}\n"
        patch_list.append(dynamic_generate_patch)
    # 调用模型找出最优补丁
    prompt = f'''
You are a professional software engineer with expertise in resolving software issues.
Your colleagues have proposed their own patch to the same software engineering issue. Your task is to analyze the issue and the code, to select the *ONE* that is most likely to solve the issue from these candidate patch.
You should return your answer as following format:
### Explanation: According to the issue description and candidate patches, .... 
### Result: Patch X

[ISSUE DESCRIPTION]
{issue}
[RELATED CODE]
{related_code}
[CANDIDATE PATCHES]
{candidate_patches_str}
[RESPONSE]
    '''
    messages = [{"role": "user", "content": prompt}]
    print("model voting prompt - ", prompt)

    response_list, usage = get_llm_response('gpt-4o-2024-05-13', messages, 0.0, n=sample)

    vote_list = []
    for response in response_list:
        res = extract_patch_num(response)
        if res != None and res >= 0 and res < len(patch_list):
            vote_list.append(res)
            print("Select Result: ", res)
        else:
            print("Select Result: ", "None")

    counter = Counter(vote_list)
    most_common_index, count = counter.most_common(1)[0]
    print("vote list: ", vote_list, "\nfinal vote for: ", most_common_index, "\nmax votes: ", count)
    return patch_list[most_common_index], most_common_index


def model_voting(issue, vote, dynamic_generate_patch=None):
    candidate_patches_str = ""
    number = 0
    patch_list = []
    for patch, count in vote.items():
        candidate_patches_str += f"\n[Patch {number}]: {count} developers have voted for this patch\n {patch}\n"
        candidate_patches_str += "=" * 100
        patch_list.append(patch)
        number += 1

    if dynamic_generate_patch:
        candidate_patches_str += f"\n[Patch {number}]: This patch claims to have been verified by a reproduced script.\n {dynamic_generate_patch}\n"
        patch_list.append(dynamic_generate_patch)
    # 调用模型找出最优补丁
    prompt = f'''
You are a professional software engineer with expertise in resolving GitHub issues.

- Your task is to identify the most likely patch to resolve a given GitHub issue based on the provided issue description and candidate patches.
- For each candidate patch, you will know how many developer have voted for it.
- Note that the most voted patch is not necessarily the best, as they may contain similar errors.
- If you believe that none of the patches can resolve the issue, output Patch None.
- You should return your answer as following format:
### Explanation: According to the issue description and candidate patches, .... 
### Result: Patch X

[ISSUE DESCRIPTION]
{issue}
[Candidate Patches]
{candidate_patches_str}
[RESPONSE]
'''
    messages = [{"role": "user", "content": prompt}]

    print("model voting prompt - ", prompt)

    response_list, usage = get_llm_response('', messages)
    response = response_list[0]

    print("model voting answer - ", response)

    res = extract_patch_num(response)

    if res != None and res >= 0 and res < len(patch_list):
        if res == len(patch_list) - 1 and dynamic_generate_patch != None:
            return patch_list[res], True
        return patch_list[res], False
    else:
        return "", False

   

def parse_patch(patch):
    """
    Parse a git patch into a structured format.

    Parameters:
        patch (str): The git patch as a string.

    Returns:
        list: A list of dictionaries representing the file changes and hunks.
    """
    file_changes = []
    current_file = None
    current_hunk = None
    deleted_lines = 0

    patch_lines = patch.split("\n")
    for line in patch_lines:
        if line.startswith("diff --git"):
            # Reset for new files
            if current_file:
                file_changes.append(current_file)
            current_file = {"file": "", "hunks": []}
        elif line.startswith("--- a/"):
            pass
        elif line.startswith("+++ b/"):
            if current_file is not None:
                current_file["file"] = line[6:]
        elif line.startswith("@@ "):
            if current_file is not None:
                match = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
                if match:
                    current_hunk = {"start_line": int(match.group(2)), "changes": []}
                    current_file["hunks"].append(current_hunk)
                    deleted_lines = 0
                    added_lines = 0
        elif line.startswith("+") or line.startswith("-"):
            if current_hunk is not None:
                change_type = "add" if line.startswith("+") else "delete"
                if change_type == "delete":
                    deleted_lines += 1
                    current_hunk["changes"].append(
                        {
                            "type": change_type,
                            "content": line[1:].strip(),
                            "line": current_hunk["start_line"] - added_lines,
                        }
                    )
                    current_hunk["start_line"] += 1
                else:
                    added_lines += 1
                    current_hunk["changes"].append(
                        {
                            "type": change_type,
                            "content": line[1:].strip(),
                            "line": current_hunk["start_line"] - deleted_lines,
                        }
                    )
                    current_hunk["start_line"] += 1
        else:
            if current_hunk is not None:
                current_hunk["start_line"] += 1

    if current_file:
        file_changes.append(current_file)
    return file_changes



if __name__ == "__main__":
    # test_parse()

    # Example Usage
    code1 = """
class MyClass:
    def existing_method(self):
        pass
"""

    code2 = """
class MyClass:
    def existing_method(self):
        pass

    async def new_method(self):
        pass
"""

    print(is_just_new_function(code1, code2))  # Output: True