#!/usr/bin/env python3
"""
只处理ok_ids.txt中列出的特定轨迹文件
"""

import os
import json
import glob
import sys
from pathlib import Path


def get_case_id_from_filename(filename):
    """
    从文件名中提取case ID（去掉_1.json、_2.json等序号后缀）
    
    Args:
        filename: 原始文件名，如 instance_xxx_1.json
    
    Returns:
        case_id: 去掉序号后的ID，如 instance_xxx
    """
    # 去掉.json后缀
    base_name = filename.replace('.json', '')
    
    # 去掉最后的_数字序号
    parts = base_name.split('_')
    if len(parts) > 1 and parts[-1].isdigit():
        # 如果最后一部分是数字，去掉它
        case_id = '_'.join(parts[:-1])
    else:
        case_id = base_name
    
    return case_id


def process_trajectory_file(input_file, output_file):
    """
    处理单个轨迹文件
    
    Args:
        input_file: 输入的JSON文件路径
        output_file: 输出文件路径
    
    Returns:
        bool: 是否成功处理
    """
    try:
        # 读取输入文件
        with open(input_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # 检查条件 (1): result.gen 不能以 "err" 开头
        if "result" in data and "gen" in data["result"]:
            if data["result"]["gen"].startswith("err"):
                print(f"跳过文件 {input_file}: result.gen 以 'err' 开头")
                return False
        else:
            print(f"跳过文件 {input_file}: 缺少 result.gen 字段")
            return False
        
        # 构建新的对话列表
        conversation_messages = []
        
        # 添加 system_prompt (来自input字段)
        if "input" in data and "system_prompt" in data["input"]:
            system_prompt = data["input"]["system_prompt"]
            if isinstance(system_prompt, dict) and "role" in system_prompt and "content" in system_prompt:
                conversation_messages.append(system_prompt)
        
        # 添加 user_prompt (来自input字段)
        if "input" in data and "user_prompt" in data["input"]:
            user_prompt = data["input"]["user_prompt"]
            if isinstance(user_prompt, dict) and "role" in user_prompt and "content" in user_prompt:
                conversation_messages.append(user_prompt)
        
        # 添加 input.messages 列表中的内容
        if "input" in data and "messages" in data["input"]:
            messages = data["input"]["messages"]
            if isinstance(messages, list):
                for message in messages:
                    if isinstance(message, dict) and "role" in message and "content" in message:
                        conversation_messages.append(message)
        
        # 添加与input平级的messages字段中的所有内容
        if "messages" in data:
            top_level_messages = data["messages"]
            if isinstance(top_level_messages, list):
                for message in top_level_messages:
                    if isinstance(message, dict) and "role" in message and "content" in message:
                        conversation_messages.append(message)
        
        # 如果没有提取到任何消息，跳过
        if not conversation_messages:
            print(f"跳过文件 {input_file}: 没有提取到有效消息")
            return False

        for m in conversation_messages:
            r = m.get('reasoning_content', '')
            if r:
                del m['reasoning_content']
                m['content'] = f"{r}\n{m['content']}"
        
        # 写入处理后的数据，保持原始文件名
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(conversation_messages, f, ensure_ascii=False, indent=2)
        
        print(f"成功处理: {input_file} -> {output_file} ({len(conversation_messages)} 条消息)")
        return True
        
    except json.JSONDecodeError as e:
        print(f"错误处理文件 {input_file}: JSON解析错误 - {e}")
        return False
    except Exception as e:
        print(f"错误处理文件 {input_file}: {e}")
        return False


def main():
    """主函数"""
    # 设置路径
    log_dir = "out_glm47clean/pro_baseline/log"
    output_dir = f"{log_dir}/../log_processed"
    
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)
    
    # 读取ok_ids列表
    # try:
    #     with open(ok_ids_file, 'r', encoding='utf-8') as f:
    #         ok_ids = [line.strip() for line in f if line.strip()]
    # except Exception as e:
    #     print(f"错误读取ok_ids文件: {e}")
    #     return
    
    #print(f"从ok_ids.txt读取到 {len(ok_ids)} 个ID")
    
    # 获取log目录中的所有文件
    log_files = glob.glob(os.path.join(log_dir, "*.json"))
    
    if not log_files:
        print(f"在 {log_dir} 中没有找到JSON文件")
        return
    
    # 构建case_id到文件名的映射
    case_id_to_files = {}
    for log_file in log_files:
        filename = os.path.basename(log_file)
        case_id = get_case_id_from_filename(filename)
        if case_id not in case_id_to_files:
            case_id_to_files[case_id] = []
        case_id_to_files[case_id].append(log_file)
    
    print(f"在log目录中找到 {len(case_id_to_files)} 个不同的case ID")

    ok_ids = list(case_id_to_files.keys())
    
    # 处理统计
    total_ids = len(ok_ids)
    processed_files = 0
    skipped_files = 0
    error_files = 0
    
    # 处理每个ok_id
    for i, ok_id in enumerate(ok_ids, 1):
        print(f"\n[{i}/{total_ids}] 处理ID: {ok_id}")
        
        if ok_id not in case_id_to_files:
            print(f"  警告: 在log目录中找不到对应的文件")
            skipped_files += 1
            continue
        
        # 获取对应的文件列表（可能有多个序号变体）
        matching_files = case_id_to_files[ok_id]
        
        if len(matching_files) > 1:
            print(f"  找到 {len(matching_files)} 个匹配文件，将处理所有变体")
        
        for input_file in matching_files:
            try:
                # 保持原始文件名输出
                output_filename = os.path.basename(input_file)
                output_file = os.path.join(output_dir, output_filename)
                
                if process_trajectory_file(input_file, output_file):
                    processed_files += 1
                else:
                    skipped_files += 1
                    
            except Exception as e:
                print(f"  处理失败: {e}")
                error_files += 1
    
    # 输出统计结果
    print(f"\n" + "="*60)
    print("处理完成统计:")
    print(f"总ID数: {total_ids}")
    print(f"成功处理: {processed_files}")
    print(f"跳过的文件: {skipped_files}")
    print(f"错误文件: {error_files}")
    
    # 列出输出文件
    output_files = glob.glob(os.path.join(output_dir, "*.json"))
    if output_files:
        print(f"\n生成的输出文件 ({len(output_files)} 个):")
        for f in sorted(output_files)[:10]:  # 只显示前10个
            print(f"  - {os.path.basename(f)}")
        if len(output_files) > 10:
            print(f"  ... 还有 {len(output_files) - 10} 个文件")


if __name__ == "__main__":
    main()