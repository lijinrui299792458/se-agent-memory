
from agents.manager import Manager
from agents.programmer import Programmer
from agents.tester import Tester
from agents.reproducer import Reproducer
from agents.searcher import Searcher
from agents.questioner import Questioner
from agents.reflector import Reflector
from agents.editor import Editor
from agents.symbol_editor import SymbolEditor
from utils.sandbox import Sandbox
from agents.expert import Expert
from utils.agent_util import PLAN, RESULT, save_trajectory, save_patches, remove_patches_to_tests, extract_commands, retrieve_searcher_final
import argparse
import json
from utils.async_p2p import run_p2p_verify
from agents.symbol_user import SymbolUser
import asyncio

related_code_map = {}
#复用之前实验的seach结果
from trace_debugger.constant import swe_bench_lite
# for item in swe_bench_lite:
#    related_code_map[item["instance_id"]] = retrieve_searcher_final(item["instance_id"], "/mnt/experiments/20240816/log")


def run_autodebug_task_single(args, item):
    pip_retry = 3
    current_try = 0
    while(current_try < pip_retry):
        current_try += 1
        try:
            trajectory = []
            namespace = "hub.example.com"
            image_name = 'swe-bench-' + item["repo"].replace('/', '_') + '-testbed'
            tag = item["version"]
            sandbox = Sandbox(namespace, image_name, tag, item)
            sandbox.start_container() # 启动沙箱
            project_path = sandbox.get_project_path()

            # reproducer = Reproducer(sandbox)
            # reproducer_result, reproducer_answer = reproducer.run(project_path,item["problem_statement"], trajectory)
            # reproduce_file = ''
            # if reproducer_result == RESULT.SUCCEED:
            #     reproduce_cmds = extract_commands(reproducer_answer)
            #     if len(reproduce_cmds) > 0:
            #         reproduce_file = reproduce_cmds[0].replace("python3 ", '').replace('python ', '').strip()
            #         print(reproduce_file)
            #         coverage_session = sandbox.get_session()
            #         coverage_code = coverage_session.execute(f"run_coverage -t {reproduce_file} -p {project_path}")
            #         print("coverage_code-\n", coverage_code)
            #         return 
            


            searcher = Searcher(sandbox)
            related_code, searcher_answer = searcher.run(project_path,item["problem_statement"], trajectory)

            expert = Expert(sandbox)
            expert_result, expert_answer = expert.run(project_path,item["problem_statement"], trajectory, related_code)

            original_patch = sandbox.get_diff_result(project_path)
            patch = remove_patches_to_tests(original_patch)

            save_trajectory(instance_id = item["instance_id"], traj_dir = args.log_path, trajectory=trajectory)
            save_patches(instance_id = item["instance_id"], patches_path=args.patches_path, patches=patch)
            if expert_result != RESULT.SUCCEED or patch.strip() == '': #如果programmer的修改不成功，或补丁为空，则不进入p2p验证
                sandbox.stop_container()
                continue

            p2p_result = asyncio.run(run_p2p_verify(item["instance_id"],patch))
            sandbox.stop_container()
            if p2p_result:
                break

        except Exception as e:
            print(f"Error occurred: {e}")
            sandbox.stop_container()

def run_autodebug_task_multi(args, item):
    pip_retry = 3
    current_try = 0
    while(current_try < pip_retry):
        current_try += 1
        try:
            trajectory = []
            namespace = "hub.example.com"
            image_name = 'swe-bench-' + item["repo"].replace('/', '_') + '-testbed'
            tag = item["version"]
            sandbox = Sandbox(namespace, image_name, tag, item)
            sandbox.start_container() # 启动沙箱
            project_path = sandbox.get_project_path()

            searcher = Searcher(sandbox)
            related_code, searcher_answer = searcher.run(project_path,item["problem_statement"], trajectory)
            
            # 创建manager agent
            manager = Manager(sandbox)
            plan, manager_answer = manager.run(project_path,item["problem_statement"], trajectory, related_code)
            voted_patch = ''

            if plan == PLAN.A or not plan:
                expert = Expert(sandbox)
                expert_result, expert_answer = expert.run(project_path,item["problem_statement"], trajectory, item["instance_id"], related_code)
                if expert_result != RESULT.SUCCEED:
                    editor = Editor(sandbox)
                    voted_patch = editor.run(project_path,item["problem_statement"], trajectory,item["instance_id"], related_code)
                # reproducer = Reproducer(sandbox)
                # reproducer_result, reproducer_answer = reproducer.run(project_path,item["problem_statement"], trajectory, related_code)
                
                # if reproducer_result == RESULT.SUCCEED:
                #     programmer = Programmer(sandbox)
                #     programmer_result, programmer_answer = programmer.run(project_path,item["problem_statement"], trajectory, item["instance_id"], related_code, reproducer_answer)
                # else:
                #     editor = Editor(sandbox)
                #     voted_patch = editor.run(project_path,item["problem_statement"], trajectory,item["instance_id"], related_code)
            else:
                editor = Editor(sandbox)
                voted_patch = editor.run(project_path,item["problem_statement"], trajectory,item["instance_id"], related_code)
                if len(final_patch) == 0:#无效投票的情况
                    expert = Expert(sandbox)
                    expert_result, expert_answer = expert.run(project_path,item["problem_statement"], trajectory, item["instance_id"], related_code)
            
            final_patch = ''
            if voted_patch == '': #如果patch不是投票投出来的，就要git diff一下
                original_patch = sandbox.get_diff_result(project_path)
                final_patch = remove_patches_to_tests(original_patch)
            else:
                final_patch = voted_patch
            
            save_trajectory(instance_id = item["instance_id"], traj_dir = args.log_path, trajectory = trajectory)
            save_patches(instance_id = item["instance_id"], patches_path = args.patches_path, patches = final_patch)

            if final_patch.strip() == '':
                sandbox.stop_container()
                continue

            p2p_result = asyncio.run(run_p2p_verify(item["instance_id"],final_patch))
            sandbox.stop_container()
            if p2p_result:
                break

        except Exception as e:
            print(f"Error occurred: {e}")
            sandbox.stop_container()

def run_autodebug_task_multi_with_symbol_agents(args, item):
    pip_retry = 3
    current_try = 0
    while(current_try < pip_retry):
        current_try += 1
        try:
            trajectory = []
            namespace = "hub.example.com"
            image_name = 'swe-bench-' + item["repo"].replace('/', '_') + '-testbed'
            tag = item["version"]
            sandbox = Sandbox(namespace, image_name, tag, item)
            sandbox.start_container() # 启动沙箱
            project_path = sandbox.get_project_path()

            # searcher = Searcher(sandbox)
            # related_code, searcher_answer = searcher.run(project_path,item["problem_statement"], trajectory)

            # related_code = related_code_map[item["instance_id"]]
            # questioner = Questioner()
            reflector = Reflector(sandbox, item)
            related_code = None
            if related_code == None or related_code == '':
                searcher = Searcher(sandbox)
                related_code, searcher_answer = searcher.run(project_path,item["problem_statement"], trajectory, reflector)          
            # 创建manager agent
            # manager = Manager(sandbox)
            # plan, manager_answer = manager.run(project_path,item["problem_statement"], trajectory, related_code)
            # symbol_patch = ''

            # save_trajectory(instance_id = item["instance_id"], traj_dir = args.log_path, trajectory=trajectory)
            # sandbox.stop_container()
            # return
            
            # modified by mengxx
            plan = PLAN.A
            if plan == PLAN.A or not plan:
                expert = Expert(sandbox)
                # expert_result, final_patch, backup_patch_expert = expert.run_beam_search(project_path,item["problem_statement"], trajectory, item["instance_id"], related_code)
                expert_result, final_patch, backup_patch_expert = expert.run(project_path,item["problem_statement"], trajectory, item["instance_id"], reflector, related_code)
            else:
                symbol_user = SymbolUser(sandbox)
                _, symbol_patch = symbol_user.run(project_path,item["problem_statement"], trajectory,item["instance_id"], item["base_commit"], related_code)
                final_patch = symbol_patch
            
            save_trajectory(instance_id = item["instance_id"], traj_dir = args.log_path, trajectory = trajectory)
            save_patches(instance_id = item["instance_id"], patches_path = args.patches_path, patches = final_patch)

            if final_patch.strip() == '':
                sandbox.stop_container()
                if current_try == pip_retry: # 如果尝试了3次，还是失败，就用backup_patch
                    if backup_patch == '':
                        backup_patch = backup_patch_expert
                    
                    if backup_patch == '':
                        original_patch = sandbox.get_diff_result(project_path)
                        backup_patch = remove_patches_to_tests(original_patch)   

                    save_patches(instance_id = item["instance_id"], patches_path=args.patches_path, patches=backup_patch)
                    print("backup_patch trigged: ", backup_patch)
                continue

            sandbox.stop_container()
            break

        except Exception as e:
            print(f"Error occurred: {e}")
            sandbox.stop_container()

def process_instances(args):
    jsonList = []
    with open(args.instances_path, 'r') as file:
        rawdata = file.read()
        jsonList = json.loads(rawdata)
    for index in range(1, len(jsonList) + 1):
        item = jsonList[index - 1]
        if args.instance_id != item["instance_id"]:
            continue
        print(f"*********************{index}/{len(jsonList)}*********************")
        run_autodebug_task_multi_with_symbol_agents(args, item)
        print(f"Finished processing item {index}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Script to handle paths.")
    parser.add_argument("--instances_path", required=True, help="Path to instances JSON file")
    parser.add_argument("--instance_id", required=True, help="instance id")
    parser.add_argument("--log_path", required=True, help="Path to the log directory")
    parser.add_argument("--patches_path", required=True, help="Path to the patches directory")
    args = parser.parse_args()
    
    process_instances(args)