import os

from constant import *

from seacher_analysis import retrieve_golden_file_and_snippet, parse_patch_file_line_num, generate_csv_dict

def retrieve_patch_file_and_snippet(instance_id, base_dir):
    import os
    patch_path = ""
    for i in range(1, 10):
        patch_name = f"{instance_id}_{i}.patch"
        if patch_name in os.listdir(base_dir):
            patch_path = os.path.join(base_dir, patch_name)

    file_info_result = {}
    if patch_path == "":
        return None
    with open(patch_path, 'r') as file:
        rawdata = file.read()
        files = parse_patch_file_line_num(rawdata)

    return files

def golden_file_snippet_in_what(patch_file_and_snippet, golden_file_and_snippet):   
    if patch_file_and_snippet is None:
        return 0, 0
    # 看golen_file是不是在patch_file里
    f = 0
    s = 0
    for file_path, lines in golden_file_and_snippet.items():
        if file_path in patch_file_and_snippet:
            f = 1
            for line in lines:
                if line in patch_file_and_snippet[file_path]:
                    s = 1
    return f, s

if __name__ == '__main__':

    fieldnames = ["instance_id", "golden_file_snippet", "patch_file_snippet", "golden_file_in_patch", "golden_snippet_in_patch"]
    data = []
    base_dir = os.path.expanduser("./experiments/20240724/patch/")
    # base_dir = "/mnt/experiments/20240723/patch/"
    result = []
    for item in jsonList:
        temp_map = {}
        id = item["instance_id"]
        temp_map["instance_id"] = id


        golden_file_and_snippet = retrieve_golden_file_and_snippet(id)
        temp_map["golden_file_snippet"] = str(golden_file_and_snippet)

        patch_file_and_snippet = retrieve_patch_file_and_snippet(id, base_dir)
        temp_map["patch_file_snippet"] = str(patch_file_and_snippet)

        temp_map["golden_file_in_patch"], temp_map["golden_snippet_in_patch"] = golden_file_snippet_in_what(patch_file_and_snippet, golden_file_and_snippet)
        # temp_map["golden_file_in_patch"], temp_map["golden_snippet_in_patch"] = 0, 0


        data.append(temp_map)

    generate_csv_dict(data, 'patch_analysis_0724.csv', fieldnames)