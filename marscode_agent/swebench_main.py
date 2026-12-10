from utils.orchestrator import Orchestrator
from utils.swebench_validate import validators # import first because it set envs for logging
from agents.expert import Expert
from agents.traj_analyzer import analysis_args
from utils.sandbox import Sandbox
from utils.agent_util import PLAN, save_trajectory, save_patches
import argparse
import json
import multiprocessing
import threading
import os
import re
import time
import sys
import traceback
import random
from pathlib import Path
from datetime import datetime

FILENAME_TRUNCATE = 220

def run_autodebug_task_claude_tool(args, item, orch_client, single_inst_mode):
    print(f"processing:", item["instance_id"])
    output_path = args.output_path
    output_file_path = os.path.join(output_path, f'task_{item["instance_id"][:FILENAME_TRUNCATE]}.log')

    with open(output_file_path, 'w', buffering=1) as log_file:
        if not single_inst_mode:
            sys.stdout = log_file
            sys.stderr = log_file

        try:
            #print(f"*********************{index}/500*********************")
            valid_patch = ''
            for current_try in range(2):
                trajectory = {
                    'result': {
                        'gen': '',
                        'val': '',
                        # 'patch': '',
                    },
                    'metrics': {
                        'analysis_args': analysis_args,

                        'tot_step': 0,

                        'cost_tokens': 0,
                        'prompt_tokens': 0,
                        'completion_tokens': 0,

                        'analysis_cost_tokens': 0,
                        'analysis_prompt_tokens': 0,
                        'analysis_completion_tokens': 0,

                        'analysis_count': 0,

                        'erase_tot_count': 0,

                        'seen_tokens': 0,
                        'erase_in_tokens': 0,
                        'erase_out_tokens': 0,
                    },
                    'input': None,
                    'messages': [],
                    'memories': None,
                }

                print('========== generating try', current_try, time.ctime())
                now = datetime.now()
                datetime_str = now.strftime('%Y%m%d%H%M%S')
                print("time: ", datetime_str)

                expert = None
                sandbox = None

                try:
                    namespace, image_name, tag = item['docker_info']
                    image_name = image_name.lower()

                    sandbox = Sandbox(namespace, image_name, tag, item)
                    sandbox.start_container() # 启动沙箱
                    project_path = sandbox.get_project_path()
                    expert = Expert(sandbox)

                    print("Expert Start!!!")
                    _, final_patch, _ = expert.run(project_path, item, trajectory, orch_client)
                    valid_patch = final_patch
                    break

                except Exception as e:
                    print(f"Error occurred: {e}")
                    trajectory['result']['gen'] = f'err-{type(e)}'
                    if expert and expert.mgr:
                        trajectory['messages'] = [m for s in expert.mgr.steps for m in s]

                    traceback.print_exc()

                    time.sleep(60) # sleep before next try

                finally:
                    if sandbox:
                        try:
                            sandbox.stop_container()
                            sandbox.destroy_all_checkpoints()
                        except Exception:
                            print('!!! CANNOT STOP CONTAINER, will try again')
                            traceback.print_exc()
                            time.sleep(10)

                            try:
                                sandbox.stop_container()
                                sandbox.destroy_all_checkpoints()
                            except Exception:
                                print('!!! CANNOT STOP CONTAINER, will give up')
                                traceback.print_exc()

            save_patches(instance_id=item["instance_id"][:FILENAME_TRUNCATE], patches_path=args.patches_path, patches=valid_patch)
            #trajectory['result']['patch'] = valid_patch

            if valid_patch.strip():
                for current_try in range(3):
                    print('========== validating patch', current_try, time.ctime())
                    try:
                        if 'validate_instance_id' in item:
                            validate_id = item['validate_instance_id']
                        else:
                            validate_id = item['instance_id']

                        if validate_id is None:
                            trajectory['result']['val'] = 'skipped'
                            print('========== SKIPPED: No validation!!')
                        else:
                            val = validators[item['validator']]({validate_id: valid_patch}, orch_client.vlock)
                            if val[validate_id]:
                                trajectory['result']['val'] = 'pass'
                                print(f"========== PASS: This instance has been successfully resolved!!")
                            else:
                                trajectory['result']['val'] = 'fail'
                                print('========== FAIL: Validation failed!!')

                        break

                    except Exception:
                        if single_inst_mode:
                            raise
                        else:
                            print(f'========== ERROR: Validation error !! (id = {item["instance_id"]})')
                            traceback.print_exc()
                            trajectory['result']['val'] = 'error'

                        time.sleep(60)  # sleep before next try

            else:
                trajectory['result']['val'] = 'nopatch'
                print(f"========== NOPATCH: Not resolved by agent !!")

        finally:
            if not single_inst_mode:
                sys.stdout = sys.__stdout__
                sys.stderr = sys.__stderr__

            save_trajectory(instance_id=item["instance_id"][:FILENAME_TRUNCATE], traj_dir=args.log_path, trajectory=trajectory)
            print(f"== finished (val = {trajectory['result']['val']} / gen = {trajectory['result']['gen']}): {item['instance_id']} @ {time.ctime()}")


def worker(task_queue, orch_client, single_inst_mode):
    while True:
        task = task_queue.get()
        if task is None:
            # 接收到结束信号，退出循环
            break
        args, item = task
        run_autodebug_task_claude_tool(args, item, orch_client, single_inst_mode)

def main(args):
    SPECIFIC_ID = os.environ.get('INSTANCE_ID')
    if SPECIFIC_ID:
        print('!! xmcp: use specific id', SPECIFIC_ID)

    jsonList = []
    need_run_set = set()

    num_processes = 15

    benchmark = json.loads(args.benchmark)
    if 'workers' in benchmark:
        num_processes = int(benchmark['workers'])

    if benchmark['type'] == 'swebench-verified':
        with open('/mnt/experiments/data/swebench-verified.json', 'r') as file:
            jsonList = json.load(file)

        for d in jsonList:
            d['validator'] = 'swebench'
            d['docker_info'] = ("hub.example.com", 'swe-bench-' + d["repo"].replace('/', '_') + '-testbed', d["version"])
            d['turn_reminder'] = True
            d['max_turn'] = 50

        subset_fn = {
            'appr100': '../subjects/approach_100.json',
            'eval200': '../subjects/eval_200.json',
        }[benchmark['subjects']]

        with open(subset_fn, 'r') as file:
            for k in json.load(file):
                need_run_set.add(k)

    elif benchmark['type'] == 'multiswebench-flash':
        with open(os.path.expanduser('~/traj-insight/Multi-SWE-bench-flash/multi_swe_bench_flash.jsonl'), 'r') as file:
            for l in file.read().splitlines():
                d = json.loads(l)
                issue = d['resolved_issues'][0]
                jsonList.append({
                    **d,
                    'base_commit': None,
                    'skip_ckg': True,
                    'custom_cwd': f'/home/{d["repo"]}',
                    'problem_statement': f'{issue["title"]}\n\n{issue["body"]}',
                    'validator': 'multiswebench',
                    'docker_info': ('mswebench', f'{d["org"]}_m_{d["repo"]}', f'pr-{d["number"]}'),
                    'turn_reminder': False,
                    'max_turn': 100,
                })
                need_run_set.add(d['instance_id'])

    elif benchmark['type'] == 'swebenchpro':
        import pandas as pd
        raw_sample_df = pd.read_csv(Path(__file__).parent / 'utils' / 'sweap' / 'external_hf_v2.csv')
        raw_sample_df = raw_sample_df.fillna("")
        raw_sample_df = raw_sample_df.set_index("instance_id", drop=False)

        def create_problem_statement(row):
            problem_statement = row['problem_statement']
            if benchmark.get('clean', False):
                return problem_statement

            requirement = row['requirements']
            interface = row['interface']

            return f"""{problem_statement}

Requirements:
{requirement}

New interfaces introduced:
{interface}"""

        def extract_files_from_patch(patch_text):
            files = re.findall(r'\+\+\+ b/([^\s]+)', patch_text)
            return files

        def create_repoqa(row, use_filelist):
            if use_filelist:
                files = extract_files_from_patch(row['patch'])
                if not files:
                    return None

                filelist = '\n'.join(f'- {fn}' for fn in files)
                filelist_prompt = f'these files in the project:\n\n{filelist}'
            else:
                filelist_prompt = 'core functionalities in the source code.'

            return f"""Your work is to review and improve the overall code quality in the cloned `{row['repo']}` project, especially issues related to {filelist_prompt}

Instruction: Onboard yourself to this project, set up a testing environment if possible, explore the major functionalities of these files, and fix any problem you find.
You should also write missing documentation and test cases for non-obvious functionalities that may confuse others.
Call task_done after you are satisfied with the code quality. You should be flexible and efficient, focusing on the important topic and typically calling task_done within 50 turns.
"""

        def get_docker_tag(row):
            uid = row['instance_id']
            repo_name = row.get('repo', '')
            repo_base, repo_name_only = repo_name.lower().split("/")
            hsh = uid.replace("instance_", "")

            if uid == "instance_element-hq__element-web-ec0f940ef0e8e3b61078f145f34dc40d1938e6c5-vnan":
                repo_name_only = 'element-web'  # Keep full name for this one case
            elif 'element-hq' in repo_name.lower() and 'element-web' in repo_name.lower():
                repo_name_only = 'element'
                if hsh.endswith('-vnan'):
                    hsh = hsh[:-5]
            # All other repos: strip -vnan suffix
            elif hsh.endswith('-vnan'):
                hsh = hsh[:-5]

            tag = f"{repo_base}.{repo_name_only}-{hsh}"
            if len(tag) > 128:
                tag = tag[:128]
            return tag

        def get_memory_static(mem_src, primary_ins, fallback_ins=None):
            if not mem_src:
                return None

            for ins in [primary_ins, fallback_ins]:
                if not ins:
                    continue
                p = f'../subjects/memory_files_{mem_src}/{ins}_1_memories.json'
                if os.path.exists(p):
                    with open(p) as f:
                        d = json.load(f)
                    return d

            return None

        def get_memory_fortool(mem_src, primary_ins, fallback_ins=None):
            for ins in [primary_ins, fallback_ins]:
                if not ins:
                    continue
                p = f'../out_{mem_src}/log/{ins[:FILENAME_TRUNCATE]}_1.json'
                if os.path.exists(p):
                    with open(p) as f:
                        d = json.load(f)
                    return d.get('memories', [])

            return None

        def get_memory_traj(mem_src, primary_ins, fallback_ins=None):
            for ins in [primary_ins, fallback_ins]:
                if not ins:
                    continue
                p = f'../out_{mem_src}/log/{ins[:FILENAME_TRUNCATE]}_1.json'
                if os.path.exists(p):
                    with open(p) as f:
                        d = json.load(f)
                    if d['result']['gen'] not in ['turn_capped', 'task_done']:
                        return None

                    msgs = [d['input']['user_prompt'], *d['messages']]
                    #for msg in msgs:
                    #    assert len(msg.get('content', '')) <= 40000

                    if d['result']['gen']=='task_done' and msgs[-1]['role']=='assistant':
                        # deal with error: An assistant message with 'tool_calls' must be followed by tool messages responding to each 'tool_call_id'
                        for tool_call in msgs[-1].get("tool_calls", []):
                            tool_call_id = tool_call["id"]
                            tool_name = tool_call["function"]["name"]
                            tool_arguments = json.loads(tool_call["function"].get("arguments", "null"))
                            tool_message = {
                                "role": "tool",
                                "content": "The current task is marked as done.",
                                "tool_call_id": tool_call_id,
                                "agent_caller": (tool_name, tool_arguments),
                            }
                            msgs.append(tool_message)

                    #print('got traj memories:', len(msgs))
                    return msgs

            return None

        get_memory = (
            {
                'tool': get_memory_fortool,
                'static': get_memory_static,
                'traj': get_memory_traj,
            }[analysis_args['mem_type']]
        ) if analysis_args.get('mem_src', None) else (lambda *__, **_: None)

        skip_empty_mem = analysis_args.get('skip_empty_mem', False)

        if benchmark['subjects'] == 'all':
            for _idx, row in raw_sample_df.iterrows():
                mem_info = get_memory(analysis_args.get('mem_src', None), row['instance_id'])
                if not mem_info and skip_empty_mem:
                    continue
                jsonList.append({
                    **row.to_dict(),
                    'base_commit': None,
                    'skip_ckg': True,
                    'custom_cwd': f'/app',
                    'problem_statement': create_problem_statement(row),
                    'validator': 'swebenchpro',
                    'docker_info': ("hub.example.com", 'swebenchpro/sweap-images', get_docker_tag(row)),
                    'turn_reminder': False,
                    'max_turn': 125,
                    'mem_info': mem_info,
                })
                need_run_set.add(row['instance_id'])

        elif benchmark['subjects'] == 'repo-qa':
            for _idx, row in raw_sample_df.iterrows():
                mem_info = get_memory(analysis_args.get('mem_src', None), row['instance_id'])
                if not mem_info and skip_empty_mem:
                    continue
                jsonList.append({
                    **row.to_dict(),
                    'validate_instance_id': None,
                    'base_commit': None,
                    'skip_ckg': True,
                    'custom_cwd': f'/app',
                    'problem_statement': create_repoqa(row, benchmark['use_filelist']),
                    'validator': 'swebenchpro',
                    'docker_info': ("hub.example.com", 'swebenchpro/sweap-images', get_docker_tag(row)),
                    'turn_reminder': False,
                    'max_turn': 125,
                    'mem_info': mem_info,
                })
                need_run_set.add(row['instance_id'])

        elif benchmark['subjects'] == 'memory-link':
            with open(f'../subjects/memory_link_{benchmark["mem_variant"]}.json', 'r') as f:
                d = json.load(f)

            for idx, (ins1, ins2) in enumerate(d):
                if isinstance(ins1, list):
                    instance_id = f'{idx}--{ins2}'
                    assert benchmark.get('use_task_a', False) == False
                    meta_mem_src = analysis_args.get('mem_src', None)
                    assert meta_mem_src in ['multi', 'gemini_multi', 'glm47_multi', 'glm47clean_multi', 'ds32_multi']
                    ins_current = ins2
                    row_current = raw_sample_df.loc[ins_current]
                    mem_info = []
                    for mem_src, mem_id in ins1:
                        if 'play/' in mem_src:
                            prefix = {'multi': 'play/', 'gemini_multi': 'gemini/', 'glm47_multi': 'glm47/', 'glm47clean_multi': 'glm47clean/', 'ds32_multi': 'ds32/'}
                            mem_src = mem_src.replace('play/', prefix[meta_mem_src])
                        else:
                            prefix = {'multi': '', 'gemini_multi': 'gemini_', 'glm47_multi': 'glm47_', 'glm47clean_multi': 'glm47clean_', 'ds32_multi': 'ds32_'}
                            mem_src = mem_src.replace('self_repoqa', f'{prefix}self_repoqa').replace('bugfix', f'{prefix}bugfix')
                        mem_info.extend(get_memory(mem_src, mem_id) or [])

                else:
                    instance_id = f'{idx}--{ins2}--{ins1}'
                    ins_current = ins1 if benchmark.get('use_task_a', False) else ins2
                    row_current = raw_sample_df.loc[ins_current]
                    mem_info = get_memory(analysis_args.get('mem_src', None), instance_id, ins1)

                if not mem_info and skip_empty_mem:
                    continue
                jsonList.append({
                    **row_current.to_dict(),
                    'instance_id': instance_id,
                    'validate_instance_id': ins_current,
                    'base_commit': None,
                    'skip_ckg': True,
                    'custom_cwd': f'/app',
                    'problem_statement': create_problem_statement(row_current),
                    'validator': 'swebenchpro',
                    'docker_info': ("hub.example.com", 'swebenchpro/sweap-images', get_docker_tag(row_current)),
                    'turn_reminder': False,
                    'max_turn': 125,
                    'mem_info': mem_info,
                })
                need_run_set.add(instance_id)
        else:
            raise RuntimeError(f'Unknown subject: {benchmark["subjects"]}')

    else:
        raise RuntimeError(f'unknown benchmark: {benchmark["type"]}')

    if SPECIFIC_ID:
        need_run_set = set(SPECIFIC_ID.split(','))

    tasks = []
    for t in jsonList:
        if t["instance_id"] in need_run_set.copy():
            done = False
            bugid = t["instance_id"]
            for serial in range(9, 0, -1):
                log_p = Path(args.log_path) / f'{t["instance_id"][:FILENAME_TRUNCATE]}_{serial}.json'
                if log_p.is_file():
                    d = json.loads(log_p.read_text())
                    #if 'result' in d and d['result']['val'] and 'PermissionDeniedError' not in d['result']['gen']: # and 'RuntimeError' not in d['result']['gen']:
                    if 'result' in d and d['result']['val'] and not d['result']['gen'].startswith('err') and not d['result']['val'].startswith('err'):
                        print('!!done', bugid)
                        done = True
                    break

            need_run_set.remove(bugid)
            
            if not done:
                tasks.append((args, t))


    print('tot tasks:', len(tasks))

    if need_run_set:
        print('!!! invalid tasks:', need_run_set)
        time.sleep(10)

    will_del = set()
    for _, task in tasks:
        orig_bugid = task['instance_id']
        for bugid in [orig_bugid, orig_bugid[:FILENAME_TRUNCATE]]:
            for p in Path(args.output_path).glob(f'task_{bugid}*.log'):
                will_del.add(p)
            for p in Path(args.patches_path).glob(f'{bugid}_*.patch'):
                will_del.add(p)
            for p in Path(args.log_path).glob(f'{bugid}_*.json'):
                will_del.add(p)

    if will_del:
        print(f'will delete {len(will_del)} files in 10 seconds')
        time.sleep(10)
        for p in will_del:
            p.unlink()

    random.seed(6)
    random.shuffle(tasks)
    #tasks.sort(key=lambda x: x[1]['instance_id'])

    #print('\n'.join([task['instance_id'] for _, task in tasks[:20]]))
    #1/0

    num_processes = min(num_processes, len(tasks))
    if len(tasks) <= 1: # use single process and disable file logging if only one job
        num_processes = 0

    # 创建任务队列和结果队列
    task_queue = multiprocessing.Queue()

    for task in tasks:
        task_queue.put(task)

    for _ in range(num_processes):
        task_queue.put(None)

    orch = Orchestrator()
    threading.Thread(target=orch.mainloop, args=(), daemon=True).start()

    # 创建并启动工作进程
    pool = []
    if num_processes > 0:
        for n in range(num_processes):
            p = multiprocessing.Process(target=worker, args=(task_queue, orch.spawn_client(), False))
            p.start()
            pool.append(p)

            print('spawned worker', n+1)
            time.sleep(40)

        for p in pool:
            p.join()

    else: # num_processes==0
        task_queue.put(None)
        worker(task_queue, orch.spawn_client(), True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Script to handle paths.")
    parser.add_argument("--benchmark", required=True, help="Benchmark name to use")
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
