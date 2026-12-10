#!/us`r/bin/env python3
"""
批量并行记忆提取器 - 改进版本
从processed目录读取case文件，提取记忆并保存到generated_memories目录
"""

import os
import json
import glob
import sys
import time
import random
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Semaphore, Lock
import traceback

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastcoding.memory.memory_llm_client import MemoryLLMClient


class BatchMemoryExtractor:
    """批量记忆提取器"""
    
    def __init__(self, max_workers):
        self.max_workers = max_workers
        self.semaphore = Semaphore(max_workers)
        self.processed_count = 0
        self.success_count = 0
        self.failed_count = 0
        self.start_time = time.time()
        self.lock = Lock()  # 用于线程安全的计数器更新
        self.output_dir = None

        self.llm_client_idx = 0
        
    def get_llm_client(self):
        with self.lock:
            idx = self.llm_client_idx = 1-self.llm_client_idx

        llm_client = MemoryLLMClient(None, idx)
        return llm_client
    
    def extract_memories_from_file(self, input_file):
        """
        从单个文件提取记忆
        
        Args:
            input_file: 输入文件路径
            
        Returns:
            dict: 处理结果
        """
        with self.semaphore:
            filename = os.path.basename(input_file)
            
            try:
                # 读取对话数据
                with open(input_file, 'r', encoding='utf-8') as f:
                    conversation_data = json.load(f)
                
                if not isinstance(conversation_data, list):
                    return {
                        'success': False,
                        'error': 'Invalid format: expected JSON array',
                        'input_file': input_file,
                        'memory_count': 0,
                        'filename': filename
                    }
                
                print(f"\n🚀 Processing: {filename}")
                print(f"   Messages: {len(conversation_data)}")

                llm_client = self.get_llm_client()

                extracted_memories = []
                length_limited = 0
                for _retry in range(5):
                    try:
                        extracted_memories = llm_client.extract_memories(conversation_data, length_limited)
                        if extracted_memories=='LENGTH_LIMIT':
                            length_limited += 1
                            extracted_memories = []
                            print('!!! LENGTH_LIMIT', length_limited, filename )
                    except Exception:
                        traceback.print_exc()
                        time.sleep(5 * 2**_retry)

                    if extracted_memories:
                        break

                if not extracted_memories:
                    print(f"   ℹ️  No memories extracted")
                    return {
                        'success': True,
                        'memories': [],
                        'memory_count': 0,
                        'input_file': input_file,
                        'filename': filename
                    }
                
                print(f"   ✅ Extracted {len(extracted_memories)} memories")
                
                # 转换为我们需要的格式（仅包含4个字段）
                memories_json = []
                for memory in extracted_memories:
                    title = memory.get('title', '')
                    content = memory.get('content', '')
                    
                    memory_entry = {
                        "title": title,
                        "content": content,
                    }
                    memories_json.append(memory_entry)
                
                return {
                    'success': True,
                    'memories': memories_json,
                    'memory_count': len(memories_json),
                    'input_file': input_file,
                    'filename': filename
                }
                
            except Exception as e:
                print(f"   ❌ Error processing {filename}: {e}")
                traceback.print_exc()
                return {
                    'success': False,
                    'error': str(e),
                    'input_file': input_file,
                    'filename': filename,
                    'memory_count': 0
                }
    
    def save_result(self, result):
        """保存结果到文件"""
        if not result['success']:
            return False
        
        try:
            filename = result['filename']
            output_filename = filename.replace('.json', '_memories.json')
            output_file = os.path.join(self.output_dir, output_filename)
            
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(result['memories'], f, ensure_ascii=False, indent=2)
            
            print(f"   💾 Saved {result['memory_count']} memories to {output_filename}")
            return True
            
        except Exception as e:
            print(f"   ❌ Error saving result for {filename}: {e}")
            return False
    
    def update_progress(self, total_files):
        """更新进度显示"""
        with self.lock:
            self.processed_count += 1
            
            elapsed_time = time.time() - self.start_time
            avg_time_per_file = elapsed_time / self.processed_count if self.processed_count > 0 else 0
            remaining_files = total_files - self.processed_count
            eta = remaining_files * avg_time_per_file
            
            print(f"\n📊 Progress: {self.processed_count}/{total_files} "
                  f"({self.processed_count/total_files*100:.1f}%)")
            print(f"   ✅ Success: {self.success_count}, ❌ Failed: {self.failed_count}")
            print(f"   ⏱️  ETA: {eta//60:.0f}m {eta%60:.0f}s")
    
    def process_batch(self, input_dir, output_dir):
        """
        批量处理所有文件
        
        Args:
            input_dir: 输入目录
            output_dir: 输出目录
        """
        self.output_dir = output_dir
        
        # 创建输出目录
        os.makedirs(output_dir, exist_ok=True)
        
        # 获取所有输入文件
        input_files = glob.glob(os.path.join(input_dir, "*.json"))
        random.shuffle(input_files)
        
        if not input_files:
            print(f"❌ No JSON files found in {input_dir}")
            return
        
        total_files = len(input_files)
        print(f"📁 Found {total_files} files to process")
        print(f"🔄 Max concurrent workers: {self.max_workers}")
        print(f"⏱️  Estimated time: {total_files * 3 // 60} minutes")
        
        # 使用线程池进行并行处理
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # 提交所有任务
            future_to_file = {
                executor.submit(self.extract_memories_from_file, input_file): input_file
                for input_file in input_files
            }
            
            # 处理完成的任务
            for future in as_completed(future_to_file):
                input_file = future_to_file[future]
                
                try:
                    result = future.result(timeout=60)  # 60秒超时
                    
                    # 更新进度
                    self.update_progress(total_files)
                    
                    if result['success']:
                        # 保存结果
                        if self.save_result(result):
                            with self.lock:
                                self.success_count += 1
                        else:
                            with self.lock:
                                self.failed_count += 1
                    else:
                        with self.lock:
                            self.failed_count += 1
                        print(f"   ❌ Failed to process {result['filename']}: {result['error']}")
                    
                except Exception as e:
                    self.update_progress(total_files)
                    with self.lock:
                        self.failed_count += 1
                    filename = os.path.basename(input_file)
                    print(f"   ❌ Exception processing {filename}: {e}")
        
        # 最终统计
        total_time = time.time() - self.start_time
        print(f"\n" + "="*60)
        print("🎉 Batch processing complete!")
        print(f"   Total files: {self.processed_count}")
        print(f"   ✅ Success: {self.success_count}")
        print(f"   ❌ Failed: {self.failed_count}")
        print(f"   ⏱️  Total time: {total_time//60:.0f}m {total_time%60:.0f}s")
        print(f"   ⚡ Avg time per file: {total_time/self.processed_count:.1f}s")
        
        # 列出输出文件
        output_files = glob.glob(os.path.join(output_dir, "*_memories.json"))
        if output_files:
            print(f"\n📁 Generated {len(output_files)} memory files:")
            for f in sorted(output_files)[:5]:  # 只显示前5个
                print(f"   - {os.path.basename(f)}")
            if len(output_files) > 5:
                print(f"   ... and {len(output_files) - 5} more files")


def main():
    """主函数"""
    # 设置路径
    input_dir = "out_glm47clean/pro_repoqa/log_processed"
    output_dir = "subjects/memory_files_glm47clean_self_repoqa"

    #input_dir = "out_glm47clean/pro_baseline/log_processed"
    #output_dir = "subjects/memory_files_glm47clean_bugfix"

    print("🚀 Starting batch memory extraction...")
    print(f"📁 Input directory: {input_dir}")
    print(f"📁 Output directory: {output_dir}")

    extractor = BatchMemoryExtractor(max_workers=6)
    
    # 开始批量处理
    extractor.process_batch(input_dir, output_dir)


if __name__ == "__main__":
    main()