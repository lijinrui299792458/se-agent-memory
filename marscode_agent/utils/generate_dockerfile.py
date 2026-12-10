
# 读取makefile文件

mapping = {}
with open("./docker/Makefile", "r") as file:
    # 按行读取
    lines = file.readlines()
    for line in lines:
        if line.startswith("	docker build"):
            key = line.split(' ')[-2]
            value = line.split(' ')[3] 
            mapping[key] = value

import json
swe_lite = set()
with open("../../swe-bench-lite.json", "r") as file:
    data = json.load(file)
    for item in data:
        repo = item["repo"]
        version = item["version"]
        swe_lite.add((repo, version))

flited_mapping = {}

for key, value in mapping.items():
    for repo, version in swe_lite:
        repo = repo.replace("/", "_")
        if repo in value and version in value:
            flited_mapping[key] = value
            # print(f"{key} {value}")
        else:
            pass

mapping = flited_mapping
import os

def check_build_log():
    failed_result = set()
    for dockerfile_path, image_name in mapping.items():
        # 提取目录路径
        dir_path = os.path.dirname(dockerfile_path) 
        log_file = os.path.join(dir_path, 'build_log_new.txt')
        with open(log_file, 'r') as f:
            content = f.read()
        if "initialize finished, build time: " in content:
            pass
            # print(f"{dockerfile_path} build success")
            new_name = "hub.example.com/" + image_name.split("/")[1]
            print(f"docker push {new_name}")
        else:
            # print(f"{image_name} build failed")
            failed_result.add(os.path.join(dir_path, 'Dockerfile_new'))
    return failed_result


def generate_dockerfile():
    template = '''
    FROM {}\n

    ENV http_proxy=http://proxy.example.com:8118
    ENV https_proxy=http://proxy.example.com:8118
    ENV no_proxy=localhost,127.0.0.1,.example.com

    RUN mkdir -p /home/swe-bench

    WORKDIR /home/swe-bench

    RUN mkdir -p /home/swe-bench/tools
    RUN mkdir -p /home/swe-bench/ckg
    RUN mkdir -p /home/swe-bench/ckg/db
    RUN mkdir -p /home/swe-bench/lsp

    # COPY lsp & RUN lsp
    COPY tools/server/python_lsp_server /home/swe-bench/lsp

    # COPY CKG & RUN CKG
    COPY tools/server/ckg_server /home/swe-bench/ckg
    COPY tools/build_ckg.py /home/swe-bench/ckg
    COPY tools/ckg_client.py /home/swe-bench/ckg
    COPY tools/protocol /home/swe-bench/ckg/protocol

    '''

    # 遍历键值对
    for dockerfile_path, image_name in mapping.items():
        # 提取目录路径
        dir_path = os.path.dirname(dockerfile_path)
        
        # 读取dockerfile_path中的内容
        SHELL_LINE = ""
        env_name = ""
        content = ""
        with open(dockerfile_path, 'r') as file:
            contents = file.readlines()
            for line in contents:
                if line.startswith("SHELL"):
                    SHELL_LINE = line
                    break
            content = '\n'.join(contents)
        if SHELL_LINE is not "":
            SHELL_LINE_list = SHELL_LINE.split('"')
            env_name = SHELL_LINE_list[7]
            


        # 新建 Dockerfile_new 文件的路径
        new_dockerfile_path = os.path.join(dir_path, 'Dockerfile_new')

        # 确保目录存在
        os.makedirs(dir_path, exist_ok=True)

        begin = template.format(image_name)

        # 安装LSP依赖

        if 'conda' in content:
            # 如果是CONDA，则要设置CONDA环境
            dep = SHELL_LINE + "RUN pip install python-lsp-server grpcio-tools tree-sitter tree-sitter-python pylint requests patch\n"

        else:
            dep = "RUN python -m pip install python-lsp-server grpcio-tools tree-sitter tree-sitter-python pylint requests patch\n"


        # 设置默认的环境
        default = '''
    RUN echo "source $(conda info --base)/etc/profile.d/conda.sh" >> ~/.bashrc && \\ 
        echo "conda activate {}" >> ~/.bashrc && \\
        echo "export PATH=$PATH:/home/swe-bench/tools" >> ~/.bashrc 
    '''
        default = default.format(env_name)

        # 设置最终的WORKDIR

        project_path = ""
        if 'conda' in content:
            # print(env_name)
            # print(env_name.split("__"))
            name = "__".join(env_name.split("__")[0 : 2])
            workdir = f"WORKDIR /home/swe-bench/{name}\n"
            project_path = workdir
            workdir = default + workdir
        else:
            for line in content.split("\n"):
                if line.startswith("WORKDIR"):
                    workdir = line + "\n"
                    project_path = workdir
                    break

        entry = """
    ENTRYPOINT ["/bin/bash"]
    """
        # 写入内容到 Dockerfile_new
        # with open(new_dockerfile_path, 'w') as f:
        #     f.write(begin + dep + workdir + entry)


        name = image_name.split("/")[1].split(":")[0]
        tag = image_name.split("/")[1].split(":")[1] 
        dockerfile_path = new_dockerfile_path
        project_path = project_path.split(" ")[1].strip()

        # print(f"name: {name}")
        # print(f"tag: {tag}")
        # print(f"dockerfile_path: {dockerfile_path}")
        # print(f"project_path: {project_path}")
        # 构建镜像
        if dockerfile_path in failed_result:
            print(f"nohup python3 build_docker_image.py {name} {tag} {dockerfile_path} {project_path} > {dir_path}/build_log_new.txt &")





failed_result = check_build_log()

if len(failed_result) == 0:
    print("All images have been built successfully.")
else:
    print('\n'.join(failed_result))

