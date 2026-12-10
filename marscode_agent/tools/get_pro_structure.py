import os
import sys

def collect_py_files(root_dir):
    py_files_structure = {}

    for dirpath, dirnames, filenames in os.walk(root_dir):
        py_files = [f for f in filenames if f.endswith('.py')]
        if py_files:
            relative_path = os.path.relpath(dirpath, root_dir)
            py_files_structure[relative_path] = py_files

    return py_files_structure

def print_py_files_structure(py_files_structure):
    pro_string = ""
    for folder, files in py_files_structure.items():
        pro_string += f"\n{folder}:\n"
        for file in files:
            pro_string += f"  {file}"
    return pro_string

def main(root_dir):
    pro_string = ""
    if os.path.isdir(root_dir):
        py_files_structure = collect_py_files(root_dir)
        pro_string = print_py_files_structure(py_files_structure)
        print(pro_string)
    else:
        print("Not a valid path!")

if __name__ == "__main__":
    root_dir = sys.argv[1]
    main(root_dir)