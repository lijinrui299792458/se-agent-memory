"""
Bash tool for executing command line operations
"""

import subprocess
import os
import shlex
from typing import Dict, Any
from .base import ToolResult, ToolError


class BashTool:
    """Tool for executing bash commands"""
    
    def __init__(self, working_directory: str = None):
        """
        Initialize the bash tool
        
        Args:
            working_directory: Directory to execute commands in. Defaults to current directory.
        """
        self.working_directory = working_directory or os.getcwd()
        self.name = "bash"
    
    def get_tool_definition(self) -> Dict[str, Any]:
        """
        Get the tool definition for LLM
        
        Returns:
            Tool definition dictionary
        """
        return {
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
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The bash command to run. Required unless the tool is being restarted."
                        }
                    },
                    "required": ["command"]
                }
            }
        }
    
    def execute(self, command: str) -> ToolResult:
        """
        Execute a bash command
        
        Args:
            command: The command to execute
            
        Returns:
            ToolResult containing the output or error
        """
        try:
            # Use shell=True to allow for complex commands with pipes, etc.
            result = subprocess.run(
                command,
                shell=True,
                cwd=self.working_directory,
                capture_output=True,
                text=True,
                timeout=30  # 30 second timeout
            )
            
            # Combine stdout and stderr for complete output
            output = ""
            if result.stdout:
                output += result.stdout
            if result.stderr:
                if output:
                    output += "\n"
                output += result.stderr
            
            if result.returncode != 0:
                return ToolResult(
                    output=output,
                    error=f"Command failed with exit code {result.returncode}",
                    success=False
                )
            
            return ToolResult(output=output, success=True)
            
        except subprocess.TimeoutExpired:
            return ToolResult(
                error="Command timed out after 30 seconds",
                success=False
            )
        except Exception as e:
            return ToolResult(
                error=f"Failed to execute command: {str(e)}",
                success=False
            )
    
    def __call__(self, command: str) -> ToolResult:
        """
        Make the tool callable
        
        Args:
            command: The command to execute
            
        Returns:
            ToolResult containing the output or error
        """
        return self.execute(command)