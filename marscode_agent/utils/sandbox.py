import docker
import pexpect
import time 
import subprocess
import os 
import glob
import shlex
import random

from docker.models.containers import Container

OFFLINE_SEARCH = True
class Sandbox:
    def __init__(self, namespace, name, tag, instance):
        self.namespace = namespace
        self.name = name
        self.tag = tag
        self.client = docker.from_env()
        self.container: Container | None = None
        self.shell = None
        self.commit_id = instance["base_commit"]
        self.instance_id = instance["instance_id"]
        self.shell_ready_ts = 0
        self.registered_checkpoints = []

        self.has_ckg = not instance.get("skip_ckg", False)
        print('has_ckg:', self.has_ckg)

        self.custom_cwd = instance.get('custom_cwd', None)
        print('custom_cwd', self.custom_cwd)

    def get_project_path(self):
        # 获取容器内的项目路径
        project_path = self.container.exec_run("pwd").output.decode(errors='replace').strip()
        return project_path

    def apply_patch(self, patch, project_path):
        random_integer = str(random.randint(1, 10000))
        with open(f"/tmp/{random_integer}.diff", "w", encoding="utf-8") as file:
            file.write(patch)
        copy_db_cmd = f"docker cp /tmp/{random_integer}.diff {self.container.name}:{project_path}/patch.diff"
        subprocess.run(copy_db_cmd, check=True, shell=True)
        # 构建命令
        apply_command = f"git apply --ignore-space-change --ignore-whitespace {project_path}/patch.diff"
        output = self.container.exec_run(cmd = apply_command, workdir = project_path).output.decode(errors='replace').strip()
        print("git_apply: ", output)
        return output
        


    def get_file_content(self, file_path, start_line = None, end_line = None):
        tmp_path = f'/tmp/{os.path.basename(file_path)}_{random.randrange(1000000)}.txt'
        copy_db_cmd = f"docker cp {self.container.name}:{file_path} {tmp_path}"
        subprocess.run(copy_db_cmd, check=True, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(tmp_path):
            raise RuntimeError(f"Error Occurred: {copy_db_cmd} Failed!")

        with open(tmp_path, 'r', encoding='utf-8', errors='ignore') as f:
            code = f.read()
        # 清除临时文件
        os.unlink(tmp_path)

        return code


    def start_container_build(self):
        image = f"{self.namespace}/{self.name}:{self.tag}"
        self.container = self.client.containers.run(image, detach=True, tty=True, stdin_open=True, privileged=True)
        print(f"Container {self.container.short_id} started with image {image}")

    def start_container(self):
        self.destroy_all_checkpoints() # cleanup leftover checkpoints

        image = f"{self.namespace}/{self.name}:{self.tag}"
        #host_path = '/tmp'
        #container_path = '/tmp'
        self.container = self.client.containers.run(
            image,
            detach=True,
            tty=True,
            stdin_open=True,
            privileged=True,
            cpu_period=100000,
            cpu_quota=100000 * 6,
            mem_limit='10g',
            memswap_limit='10g',
            device_read_bps=[{"Path": "/dev/vdb", "Rate": 35*1024*1024}],
            device_write_bps=[{"Path": "/dev/vdb", "Rate": 30*1024*1024}],
            device_read_iops=[{"Path": "/dev/vdb", "Rate": 2000}],
            device_write_iops=[{"Path": "/dev/vdb", "Rate": 2000}],
            blkio_weight=200,
            pids_limit=16384,
            environment={
                'PS1': r'\u@\h:\w\\$ ',
            },
            **({'working_dir': self.custom_cwd} if self.custom_cwd else {}),
            #volumes={host_path: {'bind': container_path, 'mode': 'rw'}},
        )
        print(f"Container {self.container.short_id} started with image {image}")
        _ = self.container.exec_run(cmd="mkdir -p /home/swe-bench/conda_envs/")
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        cmd = f"chmod -R 777 {project_directory}/tools && docker cp {project_directory}/tools {self.container.name}:/home/swe-bench && chmod -R 777 {project_directory}/utils/tools/server && docker cp {project_directory}/utils/tools/server {self.container.name}:/home/swe-bench/tools"
        subprocess.run(cmd, check=True, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # 安装python-3.12，为了能够兼容claude-tools
        # install_res = self.container.exec_run(cmd="conda create -p /home/swe-bench/conda_envs/py312/ python=3.12")
        # print('install_res: ', install_res)
        copy_python_cmd = f"docker cp ~/miniconda3/envs/py312 {self.container.name}:/home/swe-bench/conda_envs/py312/"
        subprocess.run(copy_python_cmd, check=True, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        #切换到问题commit
        if self.commit_id:
            checkout_res = self.container.exec_run(f"git checkout {self.commit_id}")
            print('checkout: ',checkout_res)
        # 如果是离线CKG，将离线构建的索引拷贝进容器
        if self.has_ckg:
            if OFFLINE_SEARCH:
                source_path = f'/mnt/experiments/ckg_storage/{self.instance_id}'
                file_pattern = '*_codekg.db'
                # 检查是否有匹配的db文件
                files = glob.glob(os.path.join(source_path, file_pattern))
                if not files:
                    raise FileNotFoundError(f"No files matching pattern '{file_pattern}' found in '{source_path}'.")
                print(f"Copying {files[0]} to container {self.container.name}...")
                copy_db_cmd = f"docker cp {files[0]} {self.container.name}:/home/swe-bench/offline_ckg.db"
                subprocess.run(copy_db_cmd, check=True, shell=True)
                print(f"File {files[0]} copied successfully.")

        self.spawn_bg_processes()

    def spawn_bg_processes(self):
        self.start_shell()

        # 如果是在线CKG检索，需要拉起ckg服务，并在线更新索引
        if self.has_ckg:
            if not OFFLINE_SEARCH:
                self.container.exec_run(f"/home/swe-bench/ckg/ckg_server", detach=True)
                time.sleep(15) #等待ckg服务起来
                update_ckg_session= self.get_session()
                res =update_ckg_session.execute(f"/home/swe-bench/conda_envs/py312/bin/python3 /home/swe-bench/tools/update_ckg.py -p {self.get_project_path()}", timeout = 30)
                time.sleep(60 * 4) #等待ckg db更新

            lsp_session = self.get_session()
            lsp_session.execute("nohup /home/swe-bench/tools/server/python_lsp_server &", timeout = 30 * 60)

            #time.sleep(5) #等待lsp服务起来
            self.shell_ready_ts = time.time() + 5

    def get_diff_result(self, project_path: str, base_commit=None):
        max_retries = 3
        retries = 0
        while retries < max_retries:
            try:
                if not base_commit:
                    res = self.container.exec_run(f"python3 /home/swe-bench/tools/get_diff.py -p {project_path}").output.decode(errors='replace')
                else:
                    res = self.container.exec_run(f"python3 /home/swe-bench/tools/get_diff.py -p {project_path} -c {base_commit}").output.decode(errors='replace')
                    print(base_commit)
                    print("diff res: ", res)
                return res
            except Exception as e:
                print(f"Attempt {retries + 1}: An error occurred while executing the command - {e}")
                time.sleep(2)
                retries += 1
        print(f"Failed to execute the command after {max_retries} attempts.")
        return ''
    def start_shell(self):
        if self.container:
            if self.shell and self.shell.isalive():
                try:
                    self.shell.close(force=True)  # 确保关闭之前的shell
                except Exception: # pexpect.exceptions.ExceptionPexpect: Could not terminate the child.
                    pass
            command = f'docker exec -it {self.container.id} /bin/bash'
            self.shell = pexpect.spawn(command, maxread=200000)
            self.shell.expect([r'\$ ', r'# '], timeout=10)  # 等待bash提示符
        else:
            raise Exception("Container not started. Call start_container() first.")
    def get_session(self):
        # 在获取session时启动新的shell
        self.start_shell()
        class Session:
            def __init__(self, sandbox):
                self.sandbox = sandbox
            def execute(self, command, timeout=180):
                delay = self.sandbox.shell_ready_ts - time.time()
                if delay>0:
                    time.sleep(delay)

                try:
                    # 在持久shell中执行命令
                    self.sandbox.shell.before = b''
                    self.sandbox.shell.after = b''
                    self.sandbox.shell.buffer = b''
                    self.sandbox.shell.sendline(f"(\n{command}\n);sleep .3;echo 'AGENT-FINISH''-BANNER-114' #AGENT-BEGIN-BANNER-514")
                    time.sleep(.3)

                    #self.sandbox.shell.expect([r'swe-bench@.*:.*\$ ', r'root@.*:.*# '], timeout)  # 等待bash提示符，带超时
                    self.sandbox.shell.expect(['AGENT-FINISH-BANNER-114'], timeout)  # 等待bash提示符，带超时

                    before = self.sandbox.shell.before.decode('utf-8', errors='replace')

                    result_message = before.rpartition('AGENT-BEGIN-BANNER-514')[2].replace("\x1b[?2004l\r", "").replace('\r\n', '\n')
                    return result_message
                except pexpect.TIMEOUT:
                    buffer = self.sandbox.shell.buffer.decode('utf-8', errors='replace')
                    result_message = buffer.rpartition('AGENT-BEGIN-BANNER-514')[2].replace("\x1b[?2004l\r", "").replace('\r\n', '\n')
                    #print('!!! command timeout', command)
                    #print('!!! buffer', buffer)
                    return f"Command timed out after {timeout} seconds. Partial output:\n{result_message}"
                
            def edit(self, edit_tmp_file:str, project_path:str, file_path = None, start_line = 0, end_line = 0, timeout=60):
                if not file_path:
                    command = f"python3 /home/swe-bench/tools/code_edit.py -t {shlex.quote(edit_tmp_file)} -p {shlex.quote(project_path)}"
                else:
                    command = f"python3 /home/swe-bench/tools/code_edit.py -t {shlex.quote(edit_tmp_file)} -p {shlex.quote(project_path)} -f {shlex.quote(file_path)} -s {start_line} -e {end_line}"
                try:
                    # 在持久shell中执行命令
                    self.sandbox.shell.sendline(command)
                    time.sleep(.3)
                    self.sandbox.shell.expect([r'swe-bench@.*:.*\$ ', r'root@.*:.*# '], timeout=timeout)  # 等待bash提示符，带超时
                    output = self.sandbox.shell.before.decode('utf-8', errors='replace') + self.sandbox.shell.after.decode('utf-8', errors='replace') + self.sandbox.shell.buffer.decode('utf-8', errors='replace')
                
                    # 分析输出行，排除发送的命令行和最后的提示符行
                    output_lines = output.split('\r\n')
                    if len(output_lines) > 1:
                        output_lines = output_lines[1:-1]  # 排除发送的命令行
                    return '### Observation: ' + '\n'.join(output_lines)
                except pexpect.TIMEOUT:
                    return '### Observation: ' + f"Error: Edit timed out after {timeout} seconds."
            def close(self):
                if self.sandbox.shell:
                    try:
                        self.sandbox.shell.sendline('exit')
                        self.sandbox.shell.expect(pexpect.EOF, timeout=3)
                    except pexpect.TIMEOUT:
                        pass
                    self.sandbox.shell.close(force=True)
                    self.sandbox.shell = None  # 设置shell为None
        return Session(self)
    def stop_container(self):
        if self.container:
            if self.shell and self.shell.isalive():
                self.shell.close(force=True)  # 确保关闭shell
                self.shell = None
            self.container.stop(timeout=0)
            self.container.remove()
            print(f"Container {self.container.short_id} stopped and removed")
            self.container = None
    
    def copy_to_host(self, docker_path, host_path):
        copy_cmd = f"docker cp {self.container.name}:{docker_path} {host_path}"
        subprocess.run(copy_cmd, check=True, shell=True)

    def make_checkpoint(self):
        image = f"ckpt-{self.name}-{self.tag}"
        ckpt_tag = f'{int(time.time())}-{int(random.random()*1000000)}'
        self.container.commit(image, ckpt_tag, pause=False)

        self.registered_checkpoints.append(ckpt_tag)
        return ckpt_tag

    def restore_checkpoint(self, ckpt_tag):
        self.stop_container()
        image = f"ckpt-{self.name}-{self.tag}:{ckpt_tag}"
        self.container = self.client.containers.run(
            image,
            detach=True,
            tty=True,
            stdin_open=True,
            privileged=True,
        )
        self.spawn_bg_processes()

    def destroy_all_checkpoints(self):
        print(f'!! deleting {len(self.registered_checkpoints)} checkpoints')
        for ckpt_tag in self.registered_checkpoints:
            image = f"ckpt-{self.name}-{self.tag}:{ckpt_tag}"
            self.client.images.remove(image, force=True)

        self.registered_checkpoints.clear()

if __name__ == "__main__":
    sandbox = Sandbox("hub.example.com/swebenchpro", "sweap-images", "flipt-io.flipt-flipt-io__flipt-86906cbfc3a5d3629a583f98e6301142f5f14bdb-v6bea0cc3a6fc532d7da914314f2944fc1cd04dee", {'base_commit': None, 'instance_id': None, 'skip_ckg': True})
    sandbox.start_container()
    session = sandbox.get_session()

    def run_wrapped(cmd, timeout):
        out_fn = f'/home/swe-bench/tools/claude_tools/log_{random.randrange(1000000)}.out'
        truncation_length = 32768
        command_timeout = timeout

        cmd = f"(\n{cmd}\n) >{out_fn} 2>&1"
        # print(repr(cmd))
        sandbox_res = session.execute(cmd, timeout=command_timeout)
        timed_out = ' seconds. Partial output:' in sandbox_res

        try:
            sandbox_res = session.sandbox.get_file_content(out_fn)
            if timed_out:
                sandbox_res = f"Command timed out after {command_timeout} seconds. Partial output:\n{sandbox_res}"
        except Exception:
            print('!!! cannot read output file')
            import traceback
            traceback.print_exc()

        if not sandbox_res:
            sandbox_res = "(no output)"
        elif len(sandbox_res) > truncation_length:
            sandbox_res = sandbox_res[:truncation_length] + "\n...[Truncated]"

        return sandbox_res

    print('-----')
    output = run_wrapped("ls", timeout=3)
    print(output)
    print('-----')
    output = run_wrapped("python - << 'PY'\nprint('ok')\nPY", timeout=3)
    print(output)
    print('-----')
    output = run_wrapped("echo foo; sleep 60; echo bar", timeout=3)
    print(output)
    print('-----')
    session = sandbox.get_session()
    output = session.execute("echo ggg", timeout=3)
    print(output)
    # output = session.execute("cd astropy")
    # print(output)
    # output = session.execute("ls")
    # print(output)
    # output = session.execute("conda env list")
    # print(output)
    # output = session.execute("cd miniconda3")
    # output = session.execute("ls")
    # print(output)
    # output = session.execute("pytest --no-header -rA --tb=no -p no:cacheprovider")
    # print(output)
    session.close()
    # session2 = sandbox.get_session()
    # output = session2.execute("pwd")
    # print(output)
    # session2.close()
    sandbox.stop_container()
