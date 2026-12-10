import argparse
import threading
import time
import subprocess
from ckg_client import CKGRPCQuery
ckg_server_commad = "/home/swe-bench/ckg/ckg_server"
def manage_server():
    proc = subprocess.Popen([ckg_server_commad], shell=True)
    time.sleep(60 * 10)
    try:
        proc.terminate() 
        time.sleep(5)
    except Exception as e:
        print(f"Error terminating the process: {e}")
    if proc.poll() is None:  # 检查进程是否已经终止
        print("Process did not terminate, killing it.")
        try:
            proc.kill()  # 终止失败，强制结束进程
        except Exception as e:
            print(f"Error killing the process: {e}")
    proc.wait()  # 等待进程终止
    print("Server has been stopped.")
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--project_path", type=str, required=True, help="project path")
    args = parser.parse_args()
    server_thread = threading.Thread(target=manage_server)
    server_thread.start()
    time.sleep(30)
    query = CKGRPCQuery()
    query.init_project(args.project_path)
    server_thread.join()  
    