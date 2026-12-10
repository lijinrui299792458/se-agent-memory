"""
Command Line Interface for the Coding Agent
"""

# Set tokenizers parallelism to avoid fork warnings - must be set before any imports
import os
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import warnings
import argparse
import sys
from pathlib import Path

# Suppress urllib3 LibreSSL warning on macOS
warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL 1.1.1+")

# Import readline for better input handling
try:
    import readline
    # Enable tab completion and history
    readline.parse_and_bind("tab: complete")
    readline.parse_and_bind("set editing-mode emacs")
except ImportError:
    # readline not available on this system
    pass

from .agent import CodingAgent
import uuid


def print_memory_stats(agent):
    """Print memory system statistics"""
    try:
        stats = agent.get_memory_stats()
        print(f"\n🧠 Memory System Statistics:")
        print(f"  Status: {stats.get('status', 'Unknown')}")
        print(f"  Total memories: {stats.get('total_memories', 0)}")
        print(f"  Current session: {stats.get('current_session', 'N/A')}")
        print(f"  Conversations processed: {stats.get('conversations_processed', 0)}")
        
        if stats.get('status') == 'error':
            print(f"  Error: {stats.get('error', 'Unknown error')}")
    except Exception as e:
        print(f"\n[ERROR] Failed to get memory stats: {e}")


def print_all_memories(agent):
    """Print all stored memories with complete content and metadata"""
    try:
        memories = agent.get_all_memories()
        if not memories:
            print("\n💭 No memories stored yet.")
            print("Start a conversation to build up your memory bank!")
            return
        
        print(f"\n💭 Stored Memories ({len(memories)} total):")
        print("=" * 80)
        
        for i, memory in enumerate(memories, 1):
            memory_id = memory.get('id', 'N/A')
            content = memory.get('content', '')
            metadata = memory.get('metadata', {})
            
            print(f"\n### 记忆 {i}")
            print(f"ID: {memory_id}")
            
            # 显示所有metadata信息
            if metadata:
                title = metadata.get('title', 'N/A')
                scope = metadata.get('scope', 'N/A')
                tag = metadata.get('tag', 'N/A')
                created_at = metadata.get('created_at', 'N/A')
                last_modified_at = metadata.get('last_modified_at', 'N/A')
                usage_count = metadata.get('usage_count', 0)
                conversation_id = metadata.get('conversation_id', 'N/A')
                session_id = metadata.get('session_id', 'N/A')
                user_id = metadata.get('user_id', 'N/A')
                
                print(f"标题: {title}")
                print(f"范围: {scope}")
                print(f"标签: {tag}")
                print(f"创建时间: {created_at}")
                print(f"修改时间: {last_modified_at}")
                print(f"使用次数: {usage_count}")
                print(f"对话ID: {conversation_id}")
                print(f"会话ID: {session_id}")
                print(f"用户ID: {user_id}")
            
            # 显示完整内容，不截断
            print(f"内容: {content}")
            print("-" * 80)
            
    except Exception as e:
        print(f"\n[ERROR] Failed to retrieve memories: {e}")


def reset_memories(agent):
    """Reset all stored memories in current user+workspace scope"""
    try:
        # Show current scope info
        scope_info = agent.get_memory_scope_info()
        if scope_info.get('status') == 'Memory system not available':
            print("❌ Memory system not available")
            return
        
        print(f"\n🧠 Current Memory Scope:")
        print(f"   User: {scope_info.get('user_id', 'Unknown')}")
        print(f"   Workspace: {scope_info.get('workspace_name', 'Unknown')}")
        print(f"   Path: {scope_info.get('workspace_path', 'Unknown')}")
        
        confirm = input("\nAre you sure you want to clear all memories in this scope? (y/N): ").strip().lower()
        if confirm in ['y', 'yes']:
            agent.reset_memories()
        else:
            print("Memory reset cancelled.")
    except Exception as e:
        print(f"\n[ERROR] Failed to reset memories: {e}")


def show_memory_usage(agent, user_input):
    """Show relevant memories that will be used for this query"""
    try:
        if not hasattr(agent, 'memory_manager') or not agent.memory_manager:
            return
        
        # Pre-search and cache memories for the agent to use
        # This avoids duplicate searches when agent.process_user_message is called
        relevant_memories = agent.memory_manager.search_relevant_memories(user_input, limit=3)
        
        # Cache the result in the agent for later use
        agent._cached_memories = relevant_memories.copy()
        agent._cached_query = user_input
        
        if relevant_memories:
            MEMORY_BG = '\033[44m'  # Blue background for memory info
            WHITE = '\033[37m'      # White text
            RESET = '\033[0m'       # Reset color
            
            print(f"\n{MEMORY_BG}{WHITE} 🧠 Relevant Memories Found: {RESET}")
            for i, memory in enumerate(relevant_memories, 1):
                content = memory.get('content', '')
                similarity = memory.get('similarity', 0)
                # Truncate for display
                display_content = content if len(content) <= 60 else content[:57] + "..."
                
                # Display normalized similarity directly (0-1 range)
                relevance_str = f"{similarity:.3f}"
                
                print(f"  {i}. {display_content} (relevance: {relevance_str})")
    except Exception as e:
        # Silently ignore memory errors to not disrupt conversation flow
        pass


def show_memory_processing_status(agent):
    """Show memory processing status after response"""
    try:
        if not hasattr(agent, 'memory_manager') or not agent.memory_manager:
            return
        
        # Get current memory stats
        stats = agent.get_memory_stats()
        if stats.get('status') == 'active':
            MEMORY_BG = '\033[42m'  # Green background for memory status
            BLACK = '\033[30m'      # Black text
            RESET = '\033[0m'       # Reset color
            
            total_memories = stats.get('total_memories', 0)
            conversations = stats.get('conversations_processed', 0)
            
            print(f"\n{MEMORY_BG}{BLACK} 💾 Memory: {total_memories} stored | {conversations} conversations processed {RESET}")
    except Exception as e:
        # Silently ignore memory errors to not disrupt conversation flow
        pass


def print_banner():
    """Print the welcome banner"""
    print("=" * 60)
    print("FastCoding v0.1.0 - Your AI Programming Assistant")
    print("=" * 60)
    print("Type 'exit' or 'quit' to end the session")
    print("Type 'reset' to clear conversation history")
    print("Type 'help' for available commands")
    print("-" * 60)


def print_help():
    """Print help information"""
    print("\nAvailable commands:")
    print("  exit, quit    - Exit the agent")
    print("  reset         - Reset conversation history")
    print("  help          - Show this help message")
    print("  status        - Show current working directory and conversation status")
    print("  memory        - Show memory system statistics")
    print("  memories      - List all stored memories")
    print("  reset-memory  - Clear all stored memories")
    print("\nOtherwise, just type your coding question or request!")


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(description="Coding Agent CLI")
    parser.add_argument(
        "--config", 
        default="system_prompt.yaml",
        help="System prompt configuration file (default: system_prompt.yaml)"
    )
    parser.add_argument(
        "--working-dir",
        default=None,
        help="Working directory for the agent (default: current directory)"
    )
    
    args = parser.parse_args()
    
    # Set working directory
    working_dir = args.working_dir or os.getcwd()
    if not os.path.exists(working_dir):
        print(f"Error: Working directory does not exist: {working_dir}")
        sys.exit(1)
    
    # Change to working directory
    os.chdir(working_dir)
    
    print_banner()
    print(f"Working directory: {working_dir}")
    print(f"System prompt config: {args.config}")
    
    try:
        # Initialize the coding agent
        agent = CodingAgent(config_file=args.config, working_directory=working_dir)
        print("[OK] Coding Agent initialized successfully!")
        
        # Show memory system status
        memory_stats = agent.get_memory_stats()
        if memory_stats.get('status') == 'active':
            print(f"[OK] Memory system active - {memory_stats.get('total_memories', 0)} memories stored")
        elif memory_stats.get('status') == 'Memory system not available':
            print("[INFO] Memory system not available (chromadb not installed)")
        else:
            print(f"[WARN] Memory system status: {memory_stats.get('status', 'Unknown')}")
        
    except Exception as e:
        print(f"[ERROR] Failed to initialize Coding Agent: {e}")
        sys.exit(1)
    
    print("\nReady for your coding questions!\n")

    # create uuid for openapi cache
    extra_session_id = uuid.uuid4().hex[:14]
    
    # Main conversation loop
    while True:
        try:
            # Get user input with colored prompt for better role distinction
            USER_BG = '\033[46m'    # Cyan background for user
            BLACK = '\033[30m'      # Black text
            RESET = '\033[0m'       # Reset color
            user_input = input(f"{USER_BG}{BLACK} You: {RESET} ").strip()
            
            # Handle special commands
            if user_input.lower() in ['exit', 'quit']:
                print("Goodbye! Happy coding!")
                break
            
            elif user_input.lower() == 'reset':
                agent.reset_conversation()
                print("Conversation history reset!")
                continue
            
            elif user_input.lower() == 'help':
                print_help()
                continue
            
            elif user_input.lower() == 'status':
                print(f"\nWorking directory: {os.getcwd()}")
                print(f"Status: {agent.get_conversation_summary()}")
                continue
            
            elif user_input.lower() == 'memory':
                print_memory_stats(agent)
                continue
            
            elif user_input.lower() == 'memories':
                print_all_memories(agent)
                continue
            
            elif user_input.lower() == 'reset-memory':
                reset_memories(agent)
                continue
            
            elif not user_input:
                continue
            
            # Process the user message
            AGENT_BG = '\033[45m'   # Magenta background for agent
            BLACK = '\033[30m'      # Black text
            RESET = '\033[0m'       # Reset color
            
            # Show relevant memories if any were used
            show_memory_usage(agent, user_input)
            
            print(f"\n{AGENT_BG}{BLACK} Agent: {RESET} ", end="", flush=True)
            response = agent.process_user_message(user_input, session_id=extra_session_id)
            print(response)
            
            # Show memory processing status after response
            show_memory_processing_status(agent)
            
            print()  # Add extra line for readability
            
        except KeyboardInterrupt:
            print("\n\nGoodbye! Happy coding!")
            break
        except Exception as e:
            print(f"\n[ERROR] {e}")
            print("Please try again or type 'help' for available commands.\n")


if __name__ == "__main__":
    main()