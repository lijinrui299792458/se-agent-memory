"""
Configuration loader for system prompts and other settings
"""

import yaml
from pathlib import Path
from typing import Dict, Any


class ConfigLoader:
    """Loads configuration from YAML files"""
    
    def __init__(self, config_dir: str = None):
        """
        Initialize the config loader
        
        Args:
            config_dir: Directory containing config files. Defaults to ../config relative to this file.
        """
        if config_dir is None:
            # Default to config directory relative to this file
            self.config_dir = Path(__file__).parent.parent / "config"
        else:
            self.config_dir = Path(config_dir)
    
    def load_system_prompt(self, config_file: str = "system_prompt.yaml") -> str:
        """
        Load system prompt from YAML file
        
        Args:
            config_file: Name of the config file to load
            
        Returns:
            The system prompt string
            
        Raises:
            FileNotFoundError: If the config file doesn't exist
            KeyError: If 'system_prompt' key is not found in the config
        """
        config_path = self.config_dir / config_file
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        if 'system_prompt' not in config:
            raise KeyError(f"'system_prompt' key not found in {config_file}")
        
        return config['system_prompt']
    
    def load_memory_prompts(self, config_file: str = "memory_prompts.yaml") -> Dict[str, Any]:
        """
        Load memory-related prompts from YAML configuration file
        
        Args:
            config_file: Name of the memory configuration file
            
        Returns:
            Dictionary containing memory prompts
        """
        config_path = self.config_dir / config_file
        
        if not config_path.exists():
            raise FileNotFoundError(f"Memory configuration file not found: {config_path}")
        
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        return config
    
    def load_config(self, config_file: str) -> Dict[str, Any]:
        """
        Load entire configuration from YAML file
        
        Args:
            config_file: Name of the config file to load
            
        Returns:
            Dictionary containing the configuration
        """
        config_path = self.config_dir / config_file
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)