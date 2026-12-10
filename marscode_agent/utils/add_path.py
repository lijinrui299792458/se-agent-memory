import docker
import os
from sandbox import Sandbox
import json
import subprocess

pyenv_images = set([
    "django__django",
    "psf__requests",
    "scikit-learn__scikit-learn"
])


# 推送新的镜像到仓库
# print(f"Pushing new image {new_image_name} to repository...")
# client.images.push(new_image_name)

# print(f"Image {new_image_name} has been pushed successfully!")

all_docker_images = []
with open("./all_docker_images.txt", "r") as f:
    all = f.readlines()
    for line in all:
        line = line.strip()
        all_docker_images.append(line)

def generate_dockerfile_paths(root_dir):
    data = {}

    name2path = {}
    
    # 遍历根目录下的所有项目
    for project in os.listdir(root_dir):
        project_path = os.path.join(root_dir, project)
        if os.path.isdir(project_path):
            project_versions = {}
            
            # 遍历每个项目下的所有版本
            for version in os.listdir(project_path):
                version_path = os.path.join(project_path, version)
                dockerfile_path = os.path.join(version_path, 'Dockerfile')

                # 如果Dockerfile存在，记录路径
                if os.path.isfile(dockerfile_path):
                    project_versions[version] = [dockerfile_path]
            
                dockerfile_test_path = os.path.join(version_path, 'Dockerfile_test')
                if os.path.isfile(dockerfile_test_path):
                    project_versions[version].append(dockerfile_test_path)
                
                name = project.replace("__", "_")
                for image in all_docker_images:
                    if name in image and version in image:
                        name2path[image] = dockerfile_path
            if project_versions:
                data[project] = project_versions

    return data, name2path

def get_python_path(dockerfile_path):
    # 检查Dockerfile是否存在
    dockerfile_test_path = os.path.join(os.path.dirname(dockerfile_path), "Dockerfile_test")
    if os.path.isfile(dockerfile_test_path):
        dockerfile_path = dockerfile_test_path

    with open(dockerfile_path, 'r') as f:
        lines = f.readlines()
        for line in lines:
            if line.startswith("COPY --from=aorwall"):
                return line.split(" ")[2] + "/bin"



def add_path():
    with open("name2path.json", "r") as f:
        name2path = json.load(f)

    with open("./all_docker_images.txt", "r") as f:
        all = f.readlines()

        for line in all:
            line = line.strip()
            if "django" in line or "psf_requests" in line or "scikit-learn" in line:
                # 获取到这个镜像中本身的python版本

                print("docker push " + line)
                original_image_name = line
                new_image_name = line

                # path = name2path[line]

                # added_path = get_python_path(path)
                # print(line, added_path)


                # print(f"Running a temporary container from image {original_image_name}...")

                # namespace = "hub.example.com"
                # name = line.split("/")[1].split(":")[0]
                # tag = line.split("/")[1].split(":")[1]
                # sandbox = Sandbox(namespace, name, tag, "")
                # sandbox.start_container_build()
                # session = sandbox.get_session()
                # command = f"echo 'export PATH=$PATH:{added_path}' >> ~/.bashrc"
                # output = session.execute(command)
                # session.close()
                # new_image = sandbox.container.commit(new_image_name)
                # sandbox.stop_container()
                



def update_ckg_server():
    with open("./all_docker_images.txt", "r") as f:
        all = f.readlines()

        for line in all:
            line = line.strip()
            print("docker push " + line)
            original_image_name = line
            new_image_name = line

            # path = name2path[line]

            # added_path = get_python_path(path)
            # print(line, added_path)


            # print(f"Running a temporary container from image {original_image_name}...")

            namespace = "hub.example.com"
            name = line.split("/")[1].split(":")[0]
            tag = line.split("/")[1].split(":")[1]
            sandbox = Sandbox(namespace, name, tag, "")
            sandbox.start_container_build()

            cmd = f"docker cp ./tools/server/ckg_server {sandbox.container.name}:/home/swe-bench/ckg"

            subprocess.run(cmd, check=True, shell=True)
            new_image = sandbox.container.commit(new_image_name)
            sandbox.stop_container()
            break



def main():
    root_dir = 'docker'  # 将根目录路径替换为实际的路径
    data, name2path = generate_dockerfile_paths(root_dir)
    
    # 生成JSON文件
    with open('dockerfile_paths.json', 'w') as f:
        json.dump(data, f, indent=4)
    with open('name2path.json', 'w') as f:
        json.dump(name2path, f, indent=4)

if __name__ == '__main__':
    update_ckg_server()
    # main()