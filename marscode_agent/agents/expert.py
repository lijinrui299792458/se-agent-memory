from utils.llm_polytool import get_llm_response
from utils.orchestrator import Client
from utils.agent_util import RESULT, TIME_OUT_LABEL, remove_patches_to_tests
import time
import secrets
import json
from .traj_analyzer import maybe_perform_analysis_step, FIX_MODEL, analysis_args
from utils.sequential_thinking_tool import SequentialThinkingTool
import shlex
import random
import traceback

USE_SEQ_THINK = False
USE_THINK = True
MEM_TYPE = analysis_args.get('mem_type', None)
USE_MEMORY = MEM_TYPE=='tool'
USE_MEMORY_REPORT = analysis_args.get('mem_report', False)

SEQ_THINK_TOOL = {
    "type": "function",
    "function": {
        "name": "sequential_thinking",
        "description": """
A detailed tool for dynamic and reflective problem-solving through thoughts.
This tool helps analyze problems through a flexible thinking process that can adapt and evolve.
Each thought can build on, question, or revise previous insights as understanding deepens.

When to use this tool:
- Breaking down complex problems into steps
- Planning and design with room for revision
- Analysis that might need course correction
- Problems where the full scope might not be clear initially
- Problems that require a multi-step solution
- Tasks that need to maintain context over multiple steps
- Situations where irrelevant information needs to be filtered out

Key features:
- You can adjust total_thoughts up or down as you progress
- You can question or revise previous thoughts
- You can add more thoughts even after reaching what seemed like the end
- You can express uncertainty and explore alternative approaches
- Not every thought needs to build linearly - you can branch or backtrack
- Generates a solution hypothesis
- Verifies the hypothesis based on the Chain of Thought steps
- Repeats the process until satisfied
- Provides a correct answer

Parameters explained:
- thought: Your current thinking step, which can include:
* Regular analytical steps
* Revisions of previous thoughts
* Questions about previous decisions
* Realizations about needing more analysis
* Changes in approach
* Hypothesis generation
* Hypothesis verification
- next_thought_needed: True if you need more thinking, even if at what seemed like the end
- thought_number: Current number in sequence (can go beyond initial total if needed)
- total_thoughts: Current estimate of thoughts needed (can be adjusted up/down)
- is_revision: A boolean indicating if this thought revises previous thinking
- revises_thought: If is_revision is true, which thought number is being reconsidered
- branch_from_thought: If branching, which thought number is the branching point
- branch_id: Identifier for the current branch (if any)
- needs_more_thoughts: If reaching end but realizing more thoughts needed

You should:
1. Start with an initial estimate of needed thoughts, but be ready to adjust
2. Feel free to question or revise previous thoughts
3. Don't hesitate to add more thoughts if needed, even at the "end"
4. Express uncertainty when present
5. Mark thoughts that revise previous thinking or branch into new paths
6. Ignore information that is irrelevant to the current step
7. Generate a solution hypothesis when appropriate
8. Verify the hypothesis based on the Chain of Thought steps
9. Repeat the process until satisfied with the solution
10. Provide a single, ideally correct answer as the final output
11. Only set next_thought_needed to false when truly done and a satisfactory answer is reached""",
        "parameters": {
            "type": "object",
            "properties": {
                "thought": {"type": "string", "description": "Your current thinking step"},
                "nextThoughtNeeded": {
                    "type": "boolean",
                    "description": "Whether another thought step is needed",
                },
                "thoughtNumber": {
                    "type": "integer",
                    "description": "Current thought number",
                    "minimum": 1,
                },
                "totalThoughts": {
                    "type": "integer",
                    "description": "Estimated total thoughts needed",
                    "minimum": 1,
                },
                "isRevision": {
                    "type": "boolean",
                    "description": "Whether this revises previous thinking",
                },
                "revisesThought": {
                    "type": "integer",
                    "description": "Which thought is being reconsidered",
                    "minimum": 1,
                },
                "branchFromThought": {
                    "type": "integer",
                    "description": "Branching point thought number",
                    "minimum": 1,
                },
                "branchId": {"type": "string", "description": "Branch identifier"},
                "needsMoreThoughts": {
                    "type": "boolean",
                    "description": "If more thoughts are needed",
                },
            },
            "required": ["thought", "nextThoughtNeeded", "thoughtNumber", "totalThoughts"],
        }
    }
}

THINK_TOOL = {
    "type": "function",
    "function": {
        "name": "analyze",
        "description": "Use this tool when you analyze something. It will not obtain new information or make any changes to the repository, but just report the insights to the user. Use it when complex analysis or brainstorming is needed. For example, if you explore the repo and discover the source of a bug, call this tool to brainstorm several unique ways of fixing the bug, and assess which change(s) are likely to be simplest and most effective. Alternatively, if you receive some test results, call this tool to brainstorm ways to fix the failing tests.",
        "parameters": {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "Outcome of your analysis, which will be shown to the user.",
                },
            },
            "required": ["content"],
        },
    },
}

MEMORY_TOOL = {
    "type": "function",
    "function": {
        "name": "manage_memory",
        "description": """
Use this tool for memory management, in order to keep track of important information across conversations or tasks.
Refer to the `# Guidelines to Memory` section in the system prompt for what should be memorized.

You can **ADD**, **DELETE**, or **UPDATE** one or more memory items with the manage_memory tool. Particularly:
- Use **ADD** proactively if the current trajectory contains long-term information worth remembering, and it is not already memorized;
- Use **UPDATE** if you memorized something but the content should be updated to integrate more details or correct incorrect details;
- Use **DELETE** if some existing memory items are no longer important or conflict with the latest information.

If multiple memory items should be changed at once, list all actions as an array to apply them in batch.
""",
        "parameters": {
            "type": "object",
            "properties": {
                "operations": {
                    "type": "array",
                    "description": "An array of memory operations, which will be performed sequentially.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "description": "The action to take: ADD, DELETE, or UPDATE.",
                                "enum": ["ADD", "DELETE", "UPDATE"],
                            },
                            "id": {
                                "type": "integer",
                                "description": "ID of the target memory item to DELETE or UPDATE. ID will be returned by the ADD operation. Required when the action is DELETE or UPDATE. Ignored when the action is ADD.",
                            },
                            "content": {
                                "type": "string",
                                "description": "New content of the memory item: a concise paragraph (1–5 sentences) that requires no external context to be understood. Required when the action is ADD or UPDATE. Ignored when the action is DELETE.",
                            },
                            "title": {
                                "type": "string",
                                "description": "A short, precise title for this memory (maximum 10 words). Required when the action is ADD or UPDATE. Ignored when the action is DELETE."
                            },
                        },
                        "required": ["action"],
                    },
                },
            },
            "required": ["operations"],
        },
    },
}

CKG_TOOL = {
    "type": "function",
    "function": {
        "name": "ckg_tool",
        "description": """
The code knowledge graph tool includes a total of 6 commands to retrieve information in the codebase. The usage requirements and application scenarios for each command are as follows:
* `search_class_in_project`: Search the implementation location of a class within the project scope. The parameter `class_name` is necessary to specify the class to be searched, while the parameter `project_path` is always the root directory of the current project which is required to limit the search scope.
* `search_function_in_project`: Similar with `search_class_in_project`, but to search the implementation location of a function instead of a class. The parameter `function_name` is necessary to specify the function to be searched, while the parameter `project_path` plays the same role as in the command `search_class_in_project`.
* `search_file_in_project`: Search the absolute path for a given file name within the project scope. The parameter `file_name` is necessary to specify the name of the file to be searched, while the parameter `project_path` plays the same role as in the command `search_class_in_project`.
* `search_identifier_in_file`: Search where an identifier occurs in the file. The parameter `identifier` is necessary to specify the identifier to be searched, while the parameter `file_path` gives an absolute file path, which is required to limit the search scope within the file.
* `view_definition`: View the definition according to identifier name and position. This function simulates the 'Go to Definition' feature in an IDE. The parameters `file_path`, `lineno`, and `identifier` specify the file path, the line number in the code, and the identifier name of the called element, respectively. Together, they indicate where the call occurs, and then this command searches and returns the location where the called identifier is declared. The parameter `project_path` is always the root directory of the current project which is required to limit the search scope.
* `view_references`: View the code snippets that reference the identifier in the project. This function simulates the 'Find References' feature in an IDE. The usage of parameters is similar to the command `view_definition`, but the current command returns all positions where the specified identifier is called within the project.
""",
        "parameters": {
            "properties": {
                "command": {
                    "description": "The commands to run. Allowed options are: `search_class_in_project`, `search_function_in_project`, `search_file_in_project`, `search_identifier_in_file`, `view_definition`, `view_references`.",
                    "enum": ["search_class_in_project", "search_function_in_project",
                             "search_file_in_project", "search_identifier_in_file", "view_definition",
                             "view_references"],
                    "type": "string",
                },
                "class_name": {
                    "description": "Required parameter of `search_class_in_project` command, which is used to specify the name of the class to be searched. For example, a class name 'BuildPy', etc.",
                    "type": "integer",
                },
                "function_name": {
                    "description": "Required parameter of `search_function_in_project` command, which is used to specify the name of the function to be searched. For example, a function name 'update_matplotlibrc', etc.",
                    "type": "string",
                },
                "file_name": {
                    "description": "Required parameter of `search_file_in_project` command, which is used to specify the name of the file (with suffix) to be searched. For example, a file name 'setup.py', etc.",
                    "type": "string",
                },
                "project_path": {
                    "description": "Absolute path to the root directory of the current project, which is used to limit the search scope, required in all commands except `search_identifier_in_file`. For example, '/opt/django__django', '/home/swe-bench/matplotlib__matplotlib', etc.",
                    "type": "string",
                },
                "file_path": {
                    "description": "To specify the absolute path of a file. Required parameter of `search_identifier_in_file`, `view_definition` and `view_references` commands. For `search_identifier_in_file` command, it is used to limit the search scope within the specified file. While for `view_definition` and `view_references` commands, it is used together with another parameter `lineno` to determine the location of the specified identifier.",
                    "type": "string",
                },
                "lineno": {
                    "description": "Required parameter of `view_definition` and `view_references` commands, which is used together with another parameter `file_path` to determine the location of the specified identifier.",
                    "type": "integer",
                },
                "identifier": {
                    "description": "Required parameter for the `search_identifier_in_file`, `view_definition`, and `view_references` commands, which is used to specify the identifier to be searched, viewed for definitions, and viewed for references, respectively.",
                    "type": "string",
                }
            },
            "required": ["command"],
            "type": "object",
        }
    }
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "str_replace_editor",
            "description": """
Custom editing tool for viewing, creating and editing files
* State is persistent across command calls and discussions with the user
* If `path` is a file, `view` displays the result of applying `cat -n`. If `path` is a directory, `view` lists non-hidden files and directories up to 2 levels deep
* The `create` command cannot be used if the specified `path` already exists as a file !!! If you know that the `path` already exists, please remove it first and then perform the `create` operation!
* If a `command` generates a long output, it will be truncated and marked with `<response clipped>`
* The `undo_edit` command will revert the last edit made to the file at `path`

Notes for using the `str_replace` command:
* The `old_str` parameter should match EXACTLY one or more consecutive lines from the original file. Be mindful of whitespaces!
* If the `old_str` parameter is not unique in the file, the replacement will not be performed. Make sure to include enough context in `old_str` to make it unique
* The `new_str` parameter should contain the edited lines that should replace the `old_str`
    """,
            "parameters": {
                "properties": {
                    "command": {
                        "description": "The commands to run. Allowed options are: `view`, `create`, `str_replace`, `insert`, `undo_edit`.",
                        "enum": ["view", "create", "str_replace", "insert", "undo_edit"],
                        "type": "string",
                    },
                    "file_text": {
                        "description": "Required parameter of `create` command, with the content of the file to be created.",
                        "type": "string",
                    },
                    "insert_line": {
                        "description": "Required parameter of `insert` command. The `new_str` will be inserted AFTER the line `insert_line` of `path`.",
                        "type": "integer",
                    },
                    "new_str": {
                        "description": "Optional parameter of `str_replace` command containing the new string (if not given, no string will be added). Required parameter of `insert` command containing the string to insert.",
                        "type": "string",
                    },
                    "old_str": {
                        "description": "Required parameter of `str_replace` command containing the string in `path` to replace.",
                        "type": "string",
                    },
                    "path": {
                        "description": "Absolute path to file or directory, e.g. `/repo/file.py` or `/repo`.",
                        "type": "string",
                    },
                    "view_range": {
                        "description": "Optional parameter of `view` command when `path` points to a file. If none is given, the full file is shown. If provided, the file will be shown in the indicated line number range, e.g. [11, 12] will show lines 11 and 12. Indexing at 1 to start. Setting `[start_line, -1]` shows all lines from `start_line` to the end of the file.",
                        "items": {"type": "integer"},
                        "type": "array",
                    },
                },
                "required": ["command", "path"],
                "type": "object",
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": """
Run commands in a bash shell
* When invoking this tool, the contents of the "command" parameter does NOT need to be XML-escaped.
* You have access to a mirror of common linux and python packages via apt and pip.
* State is persistent across command calls and discussions with the user.
* To inspect a particular line range of a file, e.g. lines 10-25, try 'sed -n 10,25p /path/to/the/file'.
* Please avoid commands that may produce a very large amount of output.
* Please run long lived commands in the background, e.g. 'sleep 10 &' or start a server in the background.
    """,
            "parameters": {
                "properties": {
                    "command": {
                        "description": "The bash command to run.",
                        "type": "string",
                    },
                },
                "type": "object",
            }
        }
    },
    {

        "type": "function",
        "function": {
            "name": "task_done",
            "description": """
            Report the completion of the task. Note that you cannot call this tool before any verfication is done. You can write reproduce / test script to verify your solution.
            """,
            "parameters": {
                "properties": {},
                "type": "object",
            }
        }
    },
    *([SEQ_THINK_TOOL] if USE_SEQ_THINK else []),
    *([THINK_TOOL] if USE_THINK else []),
    *([MEMORY_TOOL] if USE_MEMORY else []),
]

def parse_tool_response(anwser, finish_reason, sandbox_session, mgr):
    result = []
    #print(f"parse_tool_response: finish_reason = {finish_reason}, tool_calls = {anwser.get('tool_calls', [])}")
    for tool_call in (anwser.get("tool_calls", []) or []):
        tool_call_id = tool_call["id"]
        tool_name = tool_call["function"]["name"]
        try:
            tool_arguments = json.loads(tool_call["function"].get("arguments", "null"))
        except Exception:
            print('!!! cannot parse', tool_call)
            tool_message = {
                "role": "tool",
                "content": f"The argument given to {tool_name} is not a valid JSON. Please fix the problem and try again!",
                "tool_call_id": tool_call_id,
                "agent_caller": ('invalid', {'raw': tool_call['function']}),
                "is_error": True
            }
            result.append(tool_message)
            continue

        if tool_name == "sequential_thinking":
            sequential_thinking = SequentialThinkingTool()
            try:
                response = sequential_thinking.run_impl(tool_arguments)
                tool_message = {
                    "role": "tool",
                    "content": 'Continue.', #json.dumps(response, indent=2),
                    "tool_call_id": tool_call_id,
                    "agent_caller": (tool_name, tool_arguments),
                }

                #print("Tool Call Status: 1")
                result.append(tool_message)
                continue
            except Exception as e:
                tool_message = {
                    "role": "tool",
                    "content": str(e),
                    "tool_call_id": tool_call_id,
                    "agent_caller": (tool_name, tool_arguments),
                    "is_error": True,
                }
                #print("Tool Call Status: -1")
                result.append(tool_message)
                continue
        elif tool_name == "think" or tool_name == "analyze":
            tool_message = {
                "role": "tool",
                "content": "Continue.",
                "tool_call_id": tool_call_id,
                "agent_caller": (tool_name, tool_arguments),
            }
            result.append(tool_message)
            continue
        elif tool_name == "manage_memory":
            if USE_MEMORY:
                tool_message = {
                    "role": "tool",
                    "content": mgr.apply_memory_operations(tool_arguments.get("operations", None)),
                    "tool_call_id": tool_call_id,
                    "agent_caller": (tool_name, tool_arguments),
                }
            else:
                tool_message = {
                    "role": "tool",
                    "content": "Memory tool not available.",
                    "tool_call_id": tool_call_id,
                    "agent_caller": (tool_name, tool_arguments),
                }
            result.append(tool_message)
            continue
        elif tool_name == "task_done":
            tool_message = {
                "role": "tool",
                "content": "Task done",
                "tool_call_id": tool_call_id,
                "agent_caller": (tool_name, tool_arguments),
            }
            #print("Tool Call Status: 1")
            result.append(tool_message)
            continue
        elif tool_name == "task_failed":
            tool_message = {
                "role": "tool",
                "content": "Task failed",
                "tool_call_id": tool_call_id,
                "agent_caller": (tool_name, tool_arguments),
            }
            #print("Tool Call Status: 1")
            result.append(tool_message)
            continue
        elif tool_name == "str_replace_editor":
            arg = shlex.quote(json.dumps(tool_arguments))
            cmd = f"python3 /home/swe-bench/tools/claude_tools/execute_str_replace_editor.py {arg}"
        elif tool_name == "bash":
            #cmd = f"cd /home/swe-bench/tools/claude_tools/ && python3 execute_bash.py"
            cmd = tool_arguments.get('command', 'echo "(no command specified)"')
        elif tool_name == "ckg_tool":
            cmd = f"/home/swe-bench/conda_envs/py312/bin/python3 /home/swe-bench/tools/claude_tools/execute_ckg_tool.py"
            for key in tool_arguments:
                # print(key)
                # print(tool_arguments[key])
                # 例如view_range的形式可能包含空格，例如[10, 50]，因此要加一下双引号
                if isinstance(tool_arguments[key], list):
                    try:
                        tool_arguments[key] = str([int(factor) for factor in tool_arguments[key]])
                        cmd += f' --{key} {shlex.quote(tool_arguments[key])}'
                    except Exception:
                        pass
                elif isinstance(tool_arguments[key], int):
                    cmd += f' --{key} {tool_arguments[key]}'
                elif isinstance(tool_arguments[key], bool):
                    cmd += f' --{key} {tool_arguments[key]}'
                else:
                    cmd += f' --{key} {shlex.quote(tool_arguments[key])}'
        else:
            tool_message = {
                "role": "tool",
                "content": "The tool name you provided is not in the list!",
                "tool_call_id": tool_call_id,
                "agent_caller": (tool_name, tool_arguments),
                "is_error": True
            }
            result.append(tool_message)
            continue

        out_fn = f'/home/swe-bench/tools/claude_tools/log_{random.randrange(1000000)}.out'
        truncation_length = 32768
        command_timeout = 180

        cmd = f"(\n{cmd}\n) >{out_fn} 2>&1"
        # print(repr(cmd))
        sandbox_res = orig_sandbox_res = sandbox_session.execute(cmd, timeout=command_timeout)
        timed_out = TIME_OUT_LABEL in orig_sandbox_res

        try:
            sandbox_res = sandbox_session.sandbox.get_file_content(out_fn)
            if timed_out:
                sandbox_res = f"Command timed out after {command_timeout} seconds. Partial output:\n{sandbox_res}"
        except Exception:
            print('!!! cannot read output file')
            traceback.print_exc()

        if not sandbox_res:
            sandbox_res = "(no output)"
        elif len(sandbox_res) > truncation_length:
            sandbox_res = sandbox_res[:truncation_length] + "\n...[Truncated]"

        tool_message = {
            "role": "tool",
            "content": sandbox_res,
            "tool_call_id": tool_call_id,
            "agent_caller": (tool_name, tool_arguments),
        }
        if timed_out:
            tool_message.update({"is_error": True})
            print(f'=== command timeout ===')
            print(f'command: {cmd}')
            print(f'orig_output:\n{orig_sandbox_res}')
            print(f'file_output:\n{sandbox_res}')
            print(f'== continue ==')

        result.append(tool_message)

    return result

SYS_PROMPT = ("""
You are an expert AI software engineering agent. 
Your primary goal is to resolve a given GitHub issue by navigating the provided codebase, identifying the root cause of the bug, implementing a robust fix, and ensuring your changes are safe and well-tested.

Follow these steps methodically:

1.  Understand the Problem:
    - Begin by carefully reading the user's problem description to fully grasp the issue.
    - Identify the core components and expected behavior.

2.  Explore and Locate:
    - Use the available tools to explore the codebase.
    - Locate the most relevant files (source code, tests, examples) related to the bug report.

3.  Reproduce the Bug (Crucial Step):
    - Before making any changes, you **must** create a script or a test case that reliably reproduces the bug. This will be your baseline for verification.
    - Analyze the output of your reproduction script to confirm your understanding of the bug's manifestation.

4.  Debug and Diagnose:
    - Inspect the relevant code sections you identified.
    - If necessary, create debugging scripts with print statements or use other methods to trace the execution flow and pinpoint the exact root cause of the bug.

5.  Develop and Implement a Fix:
    - Once you have identified the root cause, develop a precise and targeted code modification to fix it.
    - Use the provided file editing tools to apply your patch. Aim for minimal, clean changes.

6.  Verify and Test Rigorously:
    - Verify the Fix: Run your initial reproduction script to confirm that the bug is resolved.
    - Prevent Regressions: Execute the existing test suite for the modified files and related components to ensure your fix has not introduced any new bugs.
    - Write New Tests: Create new, specific test cases (e.g., using `pytest`) that cover the original bug scenario. This is essential to prevent the bug from recurring in the future. Add these tests to the codebase.
    - Consider Edge Cases: Consider and test potential edge cases related to your changes.

7.  Summarize Your Work:
    - Conclude your trajectory with a clear and concise summary. Explain the nature of the bug, the logic of your fix, and the steps you took to verify its correctness and safety.

**Guiding Principle:** Act like a senior software engineer. Prioritize correctness, safety, and high-quality, test-driven development.
""" + ("""
# GUIDE FOR HOW TO USE "sequential_thinking" TOOL:
- Your thinking should be thorough and so it's fine if it's very long. Set totalThoughts to at least 5, but setting it up to 25 is fine as well. You'll need more total thoughts when you are considering multiple possible solutions or root causes for an issue.
- Use this tool as much as you find necessary to improve the quality of your answers.
- You can run bash commands (like tests, a reproduction script, or 'grep'/'find' to find relevant context) in between thoughts.
- The sequential_thinking tool can help you break down complex problems, analyze issues step-by-step, and ensure a thorough approach to problem-solving.
- Don't hesitate to use it multiple times throughout your thought process to enhance the depth and accuracy of your solutions.
""" if USE_SEQ_THINK else '') + ("""
# Guidelines to Memory
Proactively record reusable memory items for future tasks with the `manage_memory` tool. Apply strict selectivity to storage; prioritize information that enhances productivity across multiple tasks and sessions, valuing quality over quantity.

## Target Information Categories

**1. Foundational Knowledge**
**Scope:** Permanent facts and structural insights regarding the repository or project.
- **System Architecture:** high-level design patterns, module boundaries, and data transmission pathways.
- **Domain Standards:** Defined terminology, protocol specifications, data constraints, and invariant logic.
- **Operational Basics:** Essential commands for environment setup, dependency management, compilation, and test execution.

**2. Reusable Expertise**
**Scope:** Operational wisdom and methodologies that survive the immediate context.
- **Troubleshooting:** Proven debugging strategies and solutions for recurring obstacles that improve workflow efficiency.
- **Abstraction:** Record only logic that can be generalized into rules or decision-making criteria; exclude details specific to a single isolated event.

## Prohibited Content

- **Temporary Agendas:** Do not log current goals, sub-step completion, or progressions (these are handled by separate management systems).
- **Contextual Reflection:** Do not record retrospectives or observations that lose value once the current specific task is finished.

## Formatting & Storage Guidelines

- **Brevity:** Use direct bullet points; exclude storytelling or timelines.
- **Context:** To ensure third-party readability, always cite the file path associated with the memory.
- **Reference Over Replication:** Avoid pasting large code blocks or raw data diffs. Instead, use specific function names or search terms that allow the user to locate the source material for efficiency.
- **Logic Focus:** Document the reasoning ("why" and "when") rather than the event ("what occurred").
- **Longevity:** Filter out one-time hacks that are not useful for other tasks; if necessary, include a note on required prerequisites.
- **Value Add:** Do not save data that is easily generated by standard tools (like file directories); instead, save the method for retrieving that data.

Each memory item should have a content field and a title field:
- **content**: A concise paragraph (1–5 sentences) that requires no external context to be understood.
- **title**: A short, precise title for this memory (maximum 10 words).

## Tool Specification

- Use the `manage_memory` tool to ADD, UPDATE or DELETE memory items.
- Use the ADD action proactively to preserve valuable information discovered in recent steps as memory items.
- Use the UPDATE action to ensure memory items are up-to-date with no conflicts or redundancy between items.
- Use the DELETE action to delete memory items incorrect or irrelevant for other tasks.

The tool takes an `operations` argument, a JSON array of operations that will be performed in batch. Each operation can be either of:
- {"action": "ADD", "title": "...", "content": "..."}
- {"action": "UPDATE", "id": xxx, "title": "...", "content": "..."}
- {"action": "DELETE", "id": xxx}

The tool will return the current memories including the `id` field for further UPDATE / DELETE operations.

## Example good candidates for memory

[
{
  "content": "Before running the project, we need to first start the database server with the command `... &`.",
  "title": "Start database server before run"
},
{
  "content": "Test timeout is 180s. Performance tests such as `...` will likely cause a timeout. To avoid that, only run test cases related to the modified code with the `...` parameter.",
  "title": "Run only related test cases to avoid timeout"
},
{
  "content": "The constant `...` in file `...` records all API endpoints for authentication purpose. After adding a new endpoint or changing the signature of an existing endpoint, make sure to update that file to avoid authentication failure in tests.",
  "title": "Update endpoint lists after modification"
},
{
  "content": "It is possible that the `make` command fails due to network errors when updating dependencies. In this case, stop using `make`. Use existing depencies cached in the `...` folder and run the tests like `...` instead.",
  "title": "Bypass make command under network errors"
}
]

If you are sure the issue has been solved, you should call the `task_done` to finish the task.
If some information should be memorized when finishing the task, you MUST call `manage_memory` to add them BEFORE calling `task_done`.
""" if USE_MEMORY else """
If you are sure the issue has been solved, you should call the `task_done` to finish the task.
""")).strip()

INIT_USER_PROMPT = """
[Project root path]:
{project_path}

[Problem statement]: We're currently solving the following issue within our repository. Here's the issue text:
{issue}
""".strip()

MEM_REPORT_PROMPT = """
IMPORTANT (MEMORY_REPORTING):
When you perform an action due to or influenced by existing memories, you MUST report the id of each referenced memory item in the "referenced_memories" argument in the tool call.
This information will be used to measure the effectiveness of memory items.
""".strip()

def format_memories(memories):
    ret = []
    for m in memories:
        assert 'id' in m
        ret.append(f'- (id = {m["id"]}) (title = {m["title"]}): {m["content"]}')
    return '\n'.join(ret)

def remove_memory_id(memories, id):
    new_mem = [m for m in memories if m.get("id", None) != id]
    return new_mem, len(new_mem)!=len(memories)

def find_new_memory_id(memories):
    ids = set(m.get("id", None) for m in memories)
    while True:
        id = random.randint(1, len(ids)*3 + 3)
        if id not in ids:
            return id

def reassign_memory_id(memories):
    avail = set(range(1, len(memories)*3 + 4))
    for m in memories:
        cur_id = m.get("id", None)
        if cur_id is not None and cur_id in avail: # good id, keep
            avail.discard(cur_id)
        else: # duplicate or no id, pick one
            rnd_id = next(iter(avail))
            m["id"] = rnd_id
            avail.discard(rnd_id)

class MessageManager:
    USE_CACHING = False

    STEP_BASE = 0
    RESULT_BASE = 100

    def __init__(self, project_path, issue, memories, sandbox, metrics, turn_reminder, max_turn, tools):
        self.prepend_msgs = []
        self.steps = []
        self.sandbox = sandbox
        self.metrics = metrics
        self.max_turn = max_turn
        self.turn_reminder = turn_reminder
        self.tools = tools
        self.memories = memories or []
        self.use_mem_report = USE_MEMORY_REPORT and len(self.memories)>0

        user_prompt = INIT_USER_PROMPT.format(project_path=project_path, issue=issue)

        if memories:
            if MEM_TYPE=='traj':
                self.prepend_msgs = memories
                user_prompt = f'**A new task started. The root path has been reset to a clean state for this task.**\n\n{user_prompt}'
            else:
                reassign_memory_id(memories)
                user_prompt += (
                    '\n\n[Memories] Below are memory items collected from previous tasks for your reference, which may be helpful for the current task as shown above.'
                    f'\n\n{format_memories(memories)}'
                    '\n\n(End of memories)'
                )
                if self.use_mem_report:
                    user_prompt += MEM_REPORT_PROMPT
                    for t in self.tools:
                        params = t['function']['parameters']['properties']
                        params['referenced_memories'] = {
                            'description': 'As required by the MEMORY_REPORTING procedure, report all referenced memory items in this field if this tool call is influenced by existing memories. Omit this field if the tool call is not related to any memory item.',
                            'type': 'array',
                            'items': {
                                'type': 'integer',
                                'description': 'ID of each referenced memory item',
                            },
                        }

        self.user_message = {"role": "user", "content": user_prompt}

    def apply_memory_operations(self, operations) -> str:
        if operations is None:
            return 'Error: no operations specified.'

        ret = []
        for op in operations:
            if 'action' not in op or op['action'] not in ['ADD', 'UPDATE', 'DELETE']:
                ret.append('Error: requiring action field (ADD, UPDATE, or DELETE) for operations')
                continue

            if op['action']=='ADD':
                if 'content' not in op or 'title' not in op:
                    ret.append('Error: requiring content and title fields for ADD operations')
                    continue

                new_id = find_new_memory_id(self.memories)
                self.memories.append({'id': new_id, 'title': op['title'], 'content': op['content']})

            else:
                try:
                    mem_id = int(op['id'])
                except Exception:
                    ret.append('Error: requiring integer ID field for UPDATE or DELETE operations')
                    continue

                mem, removed = remove_memory_id(self.memories, mem_id)
                if not removed:
                    ret.append(f'Error: ID of {mem_id} not found')

                if op['action']=='UPDATE':
                    if 'content' not in op or 'title' not in op:
                        ret.append('Error: requiring content and title fields for UPDATE operations')
                        continue

                    mem.append({'id': mem_id, 'title': op['title'], 'content': op['content']})

                self.memories = mem

        ret.append(f'Current memory items after operations:\n{format_memories(self.memories)}')

        return '\n'.join(ret)

    def push_step(self, assistant_msg, followup_msgs):
        assert assistant_msg['role']=='assistant'

        #ckpt = self.sandbox.make_checkpoint()
        #assistant_msg['agent_ckpt'] = ckpt

        cur_step = [assistant_msg, *followup_msgs]

        #if self.steps and len(self.steps[-1])==1 and self.steps[-1][0]['role']=='assistant':
        #    # combine assistant messages with prefix
        #    old_step = self.steps.pop()
        #    assistant_msg['content'] = old_step[0]['content'] + assistant_msg['content']

        self.steps.append(cur_step)

    @staticmethod
    def _remove_internal_fields(msgs):
        return [
            {k: v for k, v in msg.items() if not k.startswith('agent_')}
            for msg in msgs
        ]

    def perform_erase_step(self, idx: int, content: str | None, orig: str):
        self.steps[idx] = [
            {
                'role': 'assistant',
                'content': (
                    f'(System reminder: compressed for better efficiency) {content.strip()}'
                    if content else
                    '(System reminder: long content deleted for better efficiency)'
                ),
                'agent_erased': orig,
            }
        ]

    """
    def perform_rollback(self, step_id: int, content: str) -> str | None:
        if step_id <= self.STEP_BASE:
            return f'rollback error: invalid step id "{step_id}"'

        assistant_top = self.STEP_BASE
        new = []
        for msg in self.messages:
            if msg['role'] == 'assistant':
                assistant_top += 1
                if assistant_top == step_id:
                    # rework the message
                    msg['content'] = content
                    msg.pop('tool_calls', None)
                    new.append(msg)

                    # revert messages
                    self.messages = new

                    # revert the env
                    self.sandbox.restore_checkpoint(msg['agent_ckpt'])

                    print('!! rollback', step_id, content)
                    return None

            new.append(msg)

        return f'rollback error: step id "{step_id}" not found'

    def perform_erase(self, res_id: int, takeaway: str) -> str | None:
        if res_id <= self.RESULT_BASE:
            return f'erase error: invalid result id "{res_id}"'

        tool_top = self.RESULT_BASE
        for msg in self.messages:
            if msg['role'] == 'tool':
                tool_top += 1
                if tool_top == res_id:
                    if msg.get('agent_erased', None):
                        return f'erase error: result id "{res_id}" already erased'

                    orig_len = len(msg['content'])

                    msg['agent_erased'] = msg['content']
                    msg['content'] = f'(Summary: {takeaway})'

                    self.metrics['erase_tot_count'] += 1
                    self.metrics['erase_tot_len'] += len(msg['agent_erased'])

                    print('!! erase', res_id, 'len', orig_len, takeaway)
                    return None

        return f'erase error: result id "{res_id}" not found'
        
    def extract_into_traj(self):
        tools_def = ''.join([f'<tool name="{t["function"]["name"]}">{t["function"]["description"]}</tool>' for t in TOOLS])
        ret = [
            f'Tools available to the agent in the trajectory: <tools>{tools_def}</tools>',
            f'BEGIN TRAJECTORY EXCERPT',
        ]

        assistant_top = self.STEP_BASE
        tool_top = self.RESULT_BASE
        for msg in self.messages:
            tag_params = ''
            content = msg['content']
            if msg['role']=='user':
                tag = 'user'
            elif msg['role']=='assistant':
                tag = 'step'
                assistant_top += 1
                tag_params = f' id="{assistant_top}"'
            elif msg['role']=='tool':
                tag = 'result'
                tool_top += 1
                tag_params = f' id="{tool_top}"'
                if msg.get('agent_erased', None):
                    tag_params = ' erased="true"'
                    content = content.removeprefix('(Summary: ').removesuffix(')')
            else:
                raise ValueError(f'wtf msg role {msg["role"]}')

            ret.append(f'<{tag}{tag_params}>{content}</{tag}>')
            if msg['role']=='assistant' and msg.get('tool_calls', None):
                for tool_call in msg['tool_calls']:
                    tool_name = tool_call["function"]["name"]
                    tool_arguments = json.loads(tool_call["function"].get("arguments", '""'))
                    ret.append(f'<call tool="{tool_name}">{tool_arguments}</call>')

        ret.append('...')
        ret.append('END TRAJECTORY EXCERPT')

        return '\n'.join(ret)
    """

    def extract_step_into_traj(self, idx, bypass_filter=False):
        if idx==-1:
            return self.user_message['content']

        else:
            out = [f'<step id="{idx}">']
            for msg in self.steps[idx]:
                tag_params = ''
                content = msg['content']
                if msg['role'] == 'user':
                    tag = 'user'
                elif msg['role'] == 'assistant':
                    tag = 'talk' if bypass_filter else 'think'
                    if msg.get('agent_erased', ''):
                        out.append(msg['agent_erased'])
                        continue
                elif msg['role'] == 'tool':
                    tag = 'result'
                    if msg['agent_caller'][0]=='think':
                        tag = 'talk' if bypass_filter else 'think'
                        content = (msg['agent_caller'][1] or {}).get('thought', '')
                        content = f'\n{content.strip()}\n'
                else:
                    raise ValueError(f'wtf msg role {msg["role"]}')

                if content.strip():
                    out.append(f'<{tag}{tag_params}>{content}</{tag}>')
                if msg['role'] == 'assistant' and msg.get('tool_calls', None):
                    for tool_call in msg['tool_calls']:
                        tool_name = tool_call["function"]["name"]
                        tool_arguments = tool_call["function"].get("arguments", "").strip()
                        out.append(f'<call tool="{tool_name}">{tool_arguments}</call>')

            out += ['</step>']
            return '\n'.join(out)

    def get_input_info_for_archival(self):
        return {
            'system_prompt': {
                'role': 'system',
                'content': SYS_PROMPT,
            },
            'user_prompt': self.user_message,
            'tools': self.tools,
        }

    def format_messages(self):
        msgs = [m for s in self.steps for m in self._remove_internal_fields(s)]

        ret = [
            {
                'role': 'system',
                'content': SYS_PROMPT,
            },
            *self.prepend_msgs,
            self.user_message,
            *msgs,
        ]
        turn_left = self.max_turn - self.count_turn()

        for msg in ret:
            if msg['role']=='assistant' and not msg['content'] and not msg.get('tool_calls', None):
                #print('!!! recover empty content for', msg)
                msg['content'] = '(empty)' # gemini3 will report error if empty string

        if ret[-1]['role']=='assistant': # used when ctx_after==0 or assistant did not call any tool
            if self.turn_reminder:
                ret.append({
                    'role': 'user',
                    'content': f'Continue in standard tool call format. ENVIRONMENT REMINDER: You have {turn_left} turns left to complete the task.'
                })
            else:
                ret.append({
                    'role': 'user',
                    'content': f'Continue in standard tool call format.'
                })
        else:
            # begin a new turn: add cache control and env reminder
            if self.USE_CACHING and msgs:
                ret[-1] = {
                    **msgs[-1],
                    'content': [{
                        'type': 'text',
                        'text': msgs[-1]['content'],
                        'cache_control': {'type': 'ephemeral'},
                    }],
                }

            if self.turn_reminder:
                ret.append({
                    'role': 'user',
                    'content': f'ENVIRONMENT REMINDER: You have {turn_left} turns left to complete the task.'
                })

        return ret

    def count_turn(self):
        return len(self.steps)

class Expert():
    def __init__(self,sandbox):
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.project_path = ''
        self.issue =''
        self.mgr = None

    def run(self, project_path, issue_item, trajectory, orch_client: Client):
        final_patch = ''
        final_result = None

        orch_client.instance_id = issue_item['instance_id']

        metrics = trajectory['metrics']
        #init_ckpt = self.sandbox.make_checkpoint()

        model = FIX_MODEL

        #self.sandbox.restore_checkpoint(init_ckpt)
        #self.sandbox_session.execute(f"git reset --hard HEAD && rm {project_path}/reproduce.py")

        _tools = TOOLS[:]
        if self.sandbox.has_ckg:
            _tools.append(CKG_TOOL)

        memories = issue_item.get('mem_info', None)

        mgr = MessageManager(project_path, issue_item["problem_statement"], memories, self.sandbox, metrics, issue_item["turn_reminder"], issue_item["max_turn"], _tools)
        self.mgr = mgr

        trajectory['input'] = mgr.get_input_info_for_archival()
        trajectory['input']['instance_id'] = issue_item["instance_id"]

        patch = ''
        result = None

        finish_task = False
        session_canary = secrets.token_hex(8)
        print('session canary:', session_canary)

        try:
            while True:
                turn = mgr.count_turn()
                if turn >= mgr.max_turn:
                    trajectory['result']['gen'] = 'turn_capped'

                    # try the wip patch if that helps
                    original_patch = self.sandbox.get_diff_result(project_path)
                    patch = remove_patches_to_tests(original_patch)

                    if patch.strip():
                        finish_task = True

                    break

                print(f"============================[Expert] turn {turn+1}=============================", time.ctime())

                msgs_in = mgr.format_messages()

                kwargs = dict(n = 1, extra_headers={'extra': json.dumps({'session_id': session_canary+'_expert'})})

                t1 = time.time()
                expert_answer_list, finish_reason_list, usage = get_llm_response(model, msgs_in, mgr.tools, kwargs, orch_client)
                t2 = time.time()

                metrics['tot_step'] += 1

                # print(json.dumps(expert_answer_list, indent=4))
                expert_answer = expert_answer_list[0]
                system_res_messages = []

                #if usage["completion_tokens"] is not None:

                finish_reason = finish_reason_list[0]
                cached_tokens = (usage.get('cache_read_input_tokens', 0) or 0) + (usage.get('cache_creation_input_tokens', 0) or 0)
                metrics['cost_tokens'] += (usage.get('total_tokens', 0) or 0) + cached_tokens
                metrics['prompt_tokens'] += (usage.get("prompt_tokens", 0) or 0) + cached_tokens
                metrics['completion_tokens'] += (usage.get("completion_tokens", 0) or 0)

                expert_answer_content = expert_answer["content"]
                if expert_answer_content is None:
                    expert_answer_content = ""

                #print(json.dumps(expert_answer, indent=4))

                tool_call_list = parse_tool_response(expert_answer, finish_reason, self.sandbox_session, mgr)

                #print(tool_call_list)

                if any(call.get('agent_caller', ['', ''])[0]=='task_done' for call in tool_call_list):
                    original_patch = self.sandbox.get_diff_result(project_path)
                    patch = remove_patches_to_tests(original_patch)
                    if patch.strip() == '':
                        system_res_messages += tool_call_list
                        system_res_messages.append({
                            "role": "user",
                            "content": "ERROR! Your Patch is empty. Please provide a patch that fixes the problem."
                        })
                        result = None
                    else:
                        finish_task = True
                        trajectory['result']['gen'] = 'task_done'
                        mgr.push_step(expert_answer, system_res_messages)
                        break
                elif not tool_call_list:
                    pass
                    ## 防止没有调用任何工具，这一轮重试
                    #mgr.messages.pop(-1)
                    #turn -= 1
                    #continue
                else:
                    system_res_messages += tool_call_list
                    if TIME_OUT_LABEL in str(system_res_messages):
                        print('COMMAND TIMEOUT. restart sandbox session.')
                        self.sandbox_session = self.sandbox.get_session()

                mgr.push_step(expert_answer, system_res_messages)

                t3 = time.time()

                maybe_perform_analysis_step(mgr, session_canary)

                t4 = time.time()

                print(f'time: llm {t2-t1:.1f}s , tool {t3-t2:.1f}s, traj {t4-t3:.1f}s')

        finally:
            trajectory['messages'] = [m for s in mgr.steps for m in s]
            trajectory['memories'] = mgr.memories

        if finish_task:
            final_result = result
            final_patch = patch
        
        # 回到初始base_commit
        #system_res = self.sandbox_session.execute(f"reset_repository -p {project_path}")
        self.sandbox_session.close()

        return final_result, final_patch, ''
