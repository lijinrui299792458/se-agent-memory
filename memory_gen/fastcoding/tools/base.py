"""
Base classes for tools
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class ToolResult:
    """Represents the result of a tool execution"""
    
    output: Optional[str] = None
    error: Optional[str] = None
    success: bool = True
    
    def __str__(self) -> str:
        if self.error:
            return f"Error: {self.error}"
        return self.output or ""


class ToolError(Exception):
    """Exception raised when a tool encounters an error"""
    
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)