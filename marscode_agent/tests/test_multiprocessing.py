import multiprocessing
import time
import random
import sys
import io
import os


def run_autodebug_task_multi(task_id, duration, log_dir):
    """示例函数，用于并行运行的任务"""
    log_file_path = os.path.join(log_dir, f'task_{task_id}.log')
    with open(log_file_path, 'w') as log_file:
        sys.stdout = log_file  # 重定向标准输出到文件
        try:
            print(f"Processing task {task_id} with duration: {duration}s")
            time.sleep(duration)  # 模拟处理时间
            print(f"Finished task {task_id}")
        finally:
            sys.stdout = sys.__stdout__  # 恢复标准输出
    return task_id, duration


def worker(task_queue, log_dir):
    while True:
        task = task_queue.get()
        if task is None:
            # 接收到结束信号，退出循环
            break
        task_id, duration = task
        run_autodebug_task_multi(task_id, duration, log_dir)

def main():
    num_processes = 4  # 工作进程数量
    num_tasks = 20  # 任务数量
    log_dir = "./"

    # 创建任务队列和结果队列
    task_queue = multiprocessing.Queue()

    # 创建并启动工作进程
    pool = []
    for _ in range(num_processes):
        p = multiprocessing.Process(target=worker, args=(task_queue, log_dir))
        p.start()
        pool.append(p)

    # 生成并提交任务
    tasks = [(i, random.randint(1, 5)) for i in range(num_tasks)]  # 随机任务时长
    for task in tasks:
        task_queue.put(task)

    # 向任务队列添加结束信号
    for _ in range(num_processes):
        task_queue.put(None)

    # 等待工作进程完成
    for p in pool:
        p.join()


if __name__ == '__main__':
    main()