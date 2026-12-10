import os
import subprocess
import sys
import docker

from sandbox import Sandbox

# docker build -t hub.example.com/swe-bench-astropy_astropy-testbed:5.1 -f docker/astropy__astropy/5.1/Dockerfile_new .
# docker run -it hub.example.com/swe-bench-astropy_astropy-testbed:5.1 
# cd /home/swe-bench/ckg
# python3 build_ckg.py /home/swe-bench/astropy__astropy
# wait 15 mins 或者 等待标志词出现
# exit 
# 获取container的名称
# commit new docker image

# 确保已有的不会重复生成
def run_command(command):
    """
    运行 shell 命令并返回输出
    """
    result = subprocess.run(command, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Error running command: {command}")
        print(result.stderr)
        return None
    return result.stdout.strip()
def run_command_docker(client, container, command):
    """
    运行 shell 命令并返回输出
    """
    exec_id = client.api.exec_create(container.id, command, stderr=True, stdin=False, stdout=True, tty=False)
    print(exec_id)
    result = client.api.exec_start(exec_id, detach=False, tty=False)
    print(result)
    exit_code = client.api.exec_inspect(exec_id)['ExitCode']
    if exit_code != 0:
        raise RuntimeError(f"Error running command: {command}\nExit Code: {exit_code}\n{result.decode('utf-8')}")
    return result.decode('utf-8')

def build_docker_image(namespace, name, tag, dockerfile_path):
    """
    构建 Docker 镜像
    """
    image_name = f"{namespace}/{name}:{tag}"
    command = f"docker build -t {image_name} -f {dockerfile_path} ."
    run_command(command)
    return image_name

def run_python_script_in_container(namespace, name, tag, project_path):
    sandbox = Sandbox(namespace, name, tag, "")
    sandbox.start_container_build()
    session = sandbox.get_session()
    output = session.execute(f"python3 /home/swe-bench/ckg/build_ckg.py -p {project_path}", timeout=60 * 15)
    print(output)
    output = session.execute("rm /home/swe-bench/ckg/db/env_codekg.db")
    print(output)
    return sandbox.container.id

def commit_container_to_new_image(container_id, new_image_name):
    """
    提交修改后的容器为新镜像
    """
    run_command(f"docker commit {container_id} {new_image_name}")
    print(f"New image created: {new_image_name}")

def run(namespace, name, tag, dockerfile_path, project_path, new_image_tag):
    # 构建 Docker 镜像
    image_name = build_docker_image(namespace, name, tag, dockerfile_path)
    print(f"Built image: {image_name}")

    # 运行容器并执行 Python 脚本
    container_id = run_python_script_in_container(namespace, name, tag, project_path)
    print(f"Ran Python script in container: {container_id}")

    # 提交修改后的容器为新镜像
    new_image_name = f"{namespace}/{name}:{new_image_tag}"
    commit_container_to_new_image(container_id, new_image_name)

    # 清理容器
    run_command(f"docker rm -f {container_id}")

def main():
    # 定义参数
    namespace = "hub.example.com"
    name = "swe-bench-django_django-testbed"
    tag = "3.1"
    dockerfile_path = "docker/django__django/3.1/Dockerfile_new"
    new_image_tag = tag

    project_path = "/opt/django__django"

    run(namespace, name, tag, dockerfile_path, project_path, new_image_tag)
    

if __name__ == "__main__":
    namespace = "hub.example.com"
    name = sys.argv[1]
    tag = sys.argv[2]
    dockerfile_path = sys.argv[3]
    project_path = sys.argv[4]

    run(namespace, name, tag, dockerfile_path, project_path, tag)

