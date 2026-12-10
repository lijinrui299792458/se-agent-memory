"""
Edit tool for file operations
"""

import os
from pathlib import Path
from typing import Dict, Any, List, Optional
from .base import ToolResult, ToolError


class EditTool:
    """Tool for file editing operations"""
    
    def __init__(self, working_directory: str = None):
        """
        Initialize the edit tool
        
        Args:
            working_directory: Directory to work in. Defaults to current directory.
        """
        self.working_directory = working_directory or os.getcwd()
        self.name = "edit"
        self._file_history = {}  # Simple history tracking
    
    def get_tool_definition(self) -> Dict[str, Any]:
        """
        Get the tool definition for LLM
        
        Returns:
            Tool definition dictionary
        """
        return {
            "type": "function",
            "function": {
                "name": "edit",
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
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "enum": ["view", "create", "str_replace", "insert", "undo_edit"],
                            "description": "The commands to run. Allowed options are: `view`, `create`, `str_replace`, `insert`, `undo_edit`."
                        },
                        "path": {
                            "type": "string",
                            "description": "Absolute path to file or directory, e.g. `/repo/file.py` or `/repo`."
                        },
                        "file_text": {
                            "type": "string",
                            "description": "Required parameter of `create` command, with the content of the file to be created."
                        },
                        "view_range": {
                            "type": "array",
                            "items": {"type": "integer"},
                            "description": "Optional parameter of `view` command when `path` points to a file. If none is given, the full file is shown. If provided, the file will be shown in the indicated line number range, e.g. [11, 12] will show lines 11 and 12. Indexing at 1 to start. Setting `[start_line, -1]` shows all lines from `start_line` to the end of the file."
                        },
                        "old_str": {
                            "type": "string",
                            "description": "Required parameter of `str_replace` command containing the string in `path` to replace."
                        },
                        "new_str": {
                            "type": "string",
                            "description": "Optional parameter of `str_replace` command containing the new string (if not given, no string will be added). Required parameter of `insert` command containing the string to insert."
                        },
                        "insert_line": {
                            "type": "integer",
                            "description": "Required parameter of `insert` command. The `new_str` will be inserted AFTER the line `insert_line` of `path`."
                        }
                    },
                    "required": ["command", "path"]
                }
            }
        }
    
    def execute(self, command: str, path: str, **kwargs) -> ToolResult:
        """
        Execute an edit command
        
        Args:
            command: The command to execute
            path: The file or directory path
            **kwargs: Additional parameters based on command
            
        Returns:
            ToolResult containing the output or error
        """
        try:
            # Convert to absolute path if relative
            if not os.path.isabs(path):
                path = os.path.join(self.working_directory, path)
            
            path_obj = Path(path)
            
            if command == "view":
                return self._view(path_obj, kwargs.get("view_range"))
            elif command == "create":
                return self._create(path_obj, kwargs.get("file_text", ""))
            elif command == "str_replace":
                return self._str_replace(path_obj, kwargs.get("old_str", ""), kwargs.get("new_str", ""))
            elif command == "insert":
                return self._insert(path_obj, kwargs.get("insert_line", 0), kwargs.get("new_str", ""))
            elif command == "undo_edit":
                return self._undo_edit(path_obj)
            else:
                return ToolResult(error=f"Unknown command: {command}", success=False)
                
        except Exception as e:
            return ToolResult(error=f"Error executing {command}: {str(e)}", success=False)
    
    def _view(self, path: Path, view_range: Optional[List[int]] = None) -> ToolResult:
        """View file or directory contents"""
        if path.is_dir():
            # List directory contents
            try:
                items = []
                for item in sorted(path.iterdir()):
                    if not item.name.startswith('.'):
                        items.append(f"{'/' if item.is_dir() else ''}{item.name}")
                
                output = f"Directory: {path}\n" + "\n".join(items)
                return ToolResult(output=output)
            except Exception as e:
                return ToolResult(error=f"Cannot list directory: {str(e)}", success=False)
        
        elif path.is_file():
            # View file contents
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                
                if view_range:
                    start = max(1, view_range[0]) - 1  # Convert to 0-based
                    end = len(lines) if view_range[1] == -1 else min(len(lines), view_range[1])
                    lines = lines[start:end]
                    start_line = view_range[0]
                else:
                    start_line = 1
                
                # Add line numbers
                numbered_lines = []
                for i, line in enumerate(lines):
                    numbered_lines.append(f"{start_line + i:4d}: {line.rstrip()}")
                
                output = f"File: {path}\n" + "\n".join(numbered_lines)
                return ToolResult(output=output)
                
            except Exception as e:
                return ToolResult(error=f"Cannot read file: {str(e)}", success=False)
        
        else:
            return ToolResult(error=f"Path does not exist: {path}", success=False)
    
    def _create(self, path: Path, file_text: str) -> ToolResult:
        """Create a new file"""
        if path.exists():
            return ToolResult(error=f"File already exists: {path}", success=False)
        
        try:
            # Create parent directories if they don't exist
            path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(path, 'w', encoding='utf-8') as f:
                f.write(file_text)
            
            # Store in history for undo
            self._file_history[str(path)] = [file_text]
            
            return ToolResult(output=f"File created successfully at: {path}")
            
        except Exception as e:
            return ToolResult(error=f"Cannot create file: {str(e)}", success=False)
    
    def _str_replace(self, path: Path, old_str: str, new_str: str) -> ToolResult:
        """Replace string in file"""
        if not path.is_file():
            return ToolResult(error=f"File does not exist: {path}", success=False)
        
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Store original content for undo
            if str(path) not in self._file_history:
                self._file_history[str(path)] = []
            self._file_history[str(path)].append(content)
            
            # Perform replacement
            if old_str not in content:
                return ToolResult(error=f"String not found in file: {old_str}", success=False)
            
            # Check if old_str appears multiple times
            if content.count(old_str) > 1:
                return ToolResult(error=f"String appears multiple times in file. Please provide more context to make it unique.", success=False)
            
            new_content = content.replace(old_str, new_str)
            
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            
            return ToolResult(output=f"String replaced successfully in {path}")
            
        except Exception as e:
            return ToolResult(error=f"Cannot replace string: {str(e)}", success=False)
    
    def _insert(self, path: Path, insert_line: int, new_str: str) -> ToolResult:
        """Insert text after specified line"""
        if not path.is_file():
            return ToolResult(error=f"File does not exist: {path}", success=False)
        
        try:
            with open(path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            # Store original content for undo
            if str(path) not in self._file_history:
                self._file_history[str(path)] = []
            self._file_history[str(path)].append(''.join(lines))
            
            # Insert new content
            if insert_line < 0 or insert_line > len(lines):
                return ToolResult(error=f"Invalid line number: {insert_line}", success=False)
            
            lines.insert(insert_line, new_str + '\n')
            
            with open(path, 'w', encoding='utf-8') as f:
                f.writelines(lines)
            
            return ToolResult(output=f"Text inserted successfully at line {insert_line} in {path}")
            
        except Exception as e:
            return ToolResult(error=f"Cannot insert text: {str(e)}", success=False)
    
    def _undo_edit(self, path: Path) -> ToolResult:
        """Undo last edit to file"""
        path_str = str(path)
        
        if path_str not in self._file_history or not self._file_history[path_str]:
            return ToolResult(error=f"No edit history found for: {path}", success=False)
        
        try:
            # Restore previous content
            previous_content = self._file_history[path_str].pop()
            
            with open(path, 'w', encoding='utf-8') as f:
                f.write(previous_content)
            
            return ToolResult(output=f"Last edit undone for: {path}")
            
        except Exception as e:
            return ToolResult(error=f"Cannot undo edit: {str(e)}", success=False)
    
    def __call__(self, command: str, path: str, **kwargs) -> ToolResult:
        """
        Make the tool callable
        
        Args:
            command: The command to execute
            path: The file or directory path
            **kwargs: Additional parameters
            
        Returns:
            ToolResult containing the output or error
        """
        return self.execute(command, path, **kwargs)