import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from bash import BashTool
import asyncio
from base import ToolError
import sys


async def execute_command(**kwargs):
    tool = BashTool()

    # parse command
    command = ""
    if kwargs.get("command") == "search_entity_in_project":
        command = f"search_entity_in_project -e '{kwargs.get('entity_name')}' -p '{kwargs.get('project_path')}'"
    elif kwargs.get("command") == "search_class_in_project":
        command = f"search_class_in_project -c '{kwargs.get('class_name')}' -p '{kwargs.get('project_path')}'"
    elif kwargs.get("command") == "search_function_in_project":
        command = f"search_function_in_project -f '{kwargs.get('function_name')}' -p '{kwargs.get('project_path')}'"
    elif kwargs.get("command") == "search_file_in_project":
        command = f"search_file_in_project -f '{kwargs.get('file_name')}' -p '{kwargs.get('project_path')}'"
    elif kwargs.get("command") == "search_snippet_in_project":
        command = f"search_snippet_in_project -s '{kwargs.get('code_snippet')}' -p '{kwargs.get('project_path')}'"
    elif kwargs.get("command") == "search_identifier_in_file":
        command = f"search_identifier_in_file -f '{kwargs.get('file_path')}' -i '{kwargs.get('identifier')}'"
    elif kwargs.get("command") == "view_definition":
        command = f"review_definition -f {kwargs.get('file_path')} -p {kwargs.get('project_path')} -l {kwargs.get('lineno')} -i {kwargs.get('identifier')}"
    elif kwargs.get("command") == "view_references":
        command = f"review_references -f {kwargs.get('file_path')} -p {kwargs.get('project_path')} -l {kwargs.get('lineno')} -i {kwargs.get('identifier')}"
    else:
        return -1, f"Not vaild command: {kwargs.get('command')}"
    try:
        result = await tool(
            command=command,
        )
        return_content = ""
        if result.output is not None:
            return_content += result.output
        if result.error is not None:
            return_content += "\n" + result.error
        return 0, return_content
    except ToolError as e:
        return -1, e


if __name__ == "__main__":
    args = sys.argv[1:]
    # 将参数转换为字典
    kwargs = {}
    it = iter(args)
    for arg in it:
        if arg.startswith('--'):
            key = arg.lstrip('--')
            try:
                value = next(it)
                kwargs[key] = value
            except StopIteration:
                kwargs[key] = None
    status, output = asyncio.run(execute_command(**kwargs))
    print(f"Tool Call Status: {status}")
    print(output)