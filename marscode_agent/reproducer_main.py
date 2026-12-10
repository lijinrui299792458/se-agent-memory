
from agents.manager import Manager
from agents.programmer import Programmer
from agents.tester import Tester
from agents.reproducer import Reproducer
from agents.expert import Expert
from agents.searcher import Searcher
from utils.sandbox import Sandbox
from agents.editor import Editor
from utils.agent_util import PLAN, RESULT, save_trajectory, save_patches, remove_patches_to_tests
import argparse
import json
from utils.agent_util import run_p2p_verify
import multiprocessing
import os
import sys
from datetime import datetime

with open("./trace_debugger/ground_truth_FL_file.json", 'r') as file:
    rawdata = file.read()
    ground_truth_fl = json.loads(rawdata)

def run_reproduce_task_multi(args, item, index):
    output_path = args.output_path
    output_file_path = os.path.join(output_path, f'task_{item["instance_id"]}.log')
    with open(output_file_path, 'w') as log_file:
        sys.stdout = log_file
        try:
            print(f"*********************{index}/300*********************")
            p2p_retry = 1
            current_try = 0
            backup_patch = ''
            related_code = ''
            while(current_try < p2p_retry):
                print("current_try:", current_try)
                now = datetime.now()
                datetime_str = now.strftime('%Y%m%d%H%M%S')
                print("time: ", datetime_str)
                current_try += 1
                try:
                    trajectory = []
                    namespace = "hub.example.com"
                    image_name = 'swe-bench-' + item["repo"].replace('/', '_') + '-testbed'
                    tag = item["version"]

                    sandbox = Sandbox(namespace, image_name, tag, item["base_commit"])
                    sandbox.start_container() # 启动沙箱
                    project_path = sandbox.get_project_path()

                                        
                    reproducer = Reproducer(sandbox)
                    reproducer_result, reproducer_answer = reproducer.run(project_path,item["problem_statement"], trajectory, related_code, ground_truth_fl[item["instance_id"]])
                    

                    save_trajectory(instance_id = item["instance_id"], traj_dir = args.log_path, trajectory=trajectory)

                    # 能走到这里，说明final_patch不为空，且一定能通过p2p
                    sandbox.stop_container()
                    break
                    # p2p_result = run_p2p_verify(item["instance_id"],final_patch)
                    # if p2p_result:
                    #     break

                except Exception as e:
                    print(f"Error occurred: {e}")
                    sandbox.stop_container()
            print(f"This instance has been successfully resolved!!")
        finally:
            sys.stdout = sys.__stdout__

def worker(task_queue):
    while True:
        task = task_queue.get()
        if task is None:
            # 接收到结束信号，退出循环
            break
        args, item, index = task
        run_reproduce_task_multi(args, item, index)

def main(args):
    num_processes = 6 #不要超过7，会触发tpm限流
    num_tasks = 300

    # 创建任务队列和结果队列
    task_queue = multiprocessing.Queue()
    
    # 创建并启动工作进程
    pool = []
    for _ in range(num_processes):
        p = multiprocessing.Process(target=worker, args=(task_queue,))
        p.start()
        pool.append(p)

    jsonList = []
    with open(args.instances_path, 'r') as file:
        rawdata = file.read()
        jsonList = json.loads(rawdata)
    
    # need_run = []
    # with open("./experiments/20240724/output/20240724_marscode-agent-dev/all_preds.jsonl", 'r') as file:
    #     for line in file:
    #         try:
    #             json_obj = json.loads(line)
    #             if json_obj["model_patch"].strip() == '' :
    #                 need_run.append(json_obj["instance_id"])
    #         except json.JSONDecodeError as e:
    #             print(f"Error decoding JSON: {e}")

    tasks = [(args, jsonList[i], i+1) for i in range(num_tasks)]
    # remined = ["django__django-11133"]
    # remined = ["sympy__sympy-16792", "scikit-learn__scikit-learn-13779", "sympy__sympy-20442", "sympy__sympy-20049", "pydata__xarray-4493", "django__django-12856", "scikit-learn__scikit-learn-10949", "scikit-learn__scikit-learn-14087", "django__django-11905", "django__django-15320", "sympy__sympy-24102", "astropy__astropy-6938"]
    # print("need_run:", len(need_run))
    # tasks = []
    # for i in range(num_tasks):
    #     if jsonList[i]["instance_id"] in need_run:
    #         tasks.append((args, jsonList[i], i+1)) 


    for task in tasks:
        task_queue.put(task)
    
    for _ in range(num_processes):
        task_queue.put(None)

    for p in pool:
        p.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Script to handle paths.")
    parser.add_argument("--instances_path", required=True, help="Path to instances JSON file")
    parser.add_argument("--log_path", required=True, help="Path to the log directory")
    parser.add_argument("--patches_path", required=True, help="Path to the patches directory")
    parser.add_argument("--output_path", required=True, help="Path to the output directory")
    args = parser.parse_args()

    if not os.path.exists(args.log_path):
        os.makedirs(args.log_path)
    if not os.path.exists(args.patches_path):
        os.makedirs(args.patches_path)
    if not os.path.exists(args.output_path):
        os.makedirs(args.output_path)
    
    # process_instances(args)
    main(args)