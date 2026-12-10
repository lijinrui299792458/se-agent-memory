"""
Memory-specific LLM client using gemini-2.5-flash for cost-effective memory processing
"""

import openai
from typing import List, Dict, Any, Optional
import json
import os
import sys
import time
import httpx

# Add parent directory to path to import config_loader
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils.config_loader import ConfigLoader


class MemoryLLMClient:
    """LLM client specifically for memory operations using gemini-2.5-flash"""
    
    def __init__(self, main_llm_client=None, idx=0):
        """Initialize the memory LLM client"""
        if main_llm_client:
            # Use the same configuration as main LLM client for stability
            self.base_url = main_llm_client.base_url
            self.api_version = main_llm_client.api_version
            self.api_key = main_llm_client.api_key
            self.model_name = main_llm_client.model_name  # Use same model as main agent
            self.max_tokens = 6144  # Smaller token limit for memory operations
            
            self.client = openai.AzureOpenAI(
                azure_endpoint=self.base_url,
                api_version=self.api_version,
                api_key=self.api_key,
                timeout=httpx.Timeout(timeout=300, connect=60),
            )
        else:
            self.api_version = "2024-03-01-preview"

            self.base_url = os.getenv("OPENAPI_BASE_URL", "https://search.example.com/gpt/openapi/online/v2/crawl")

            self.api_key = os.getenv("OPEN_API_KEY", "")

            #self.model_name = "gpt-5-2025-08-07"
            #self.model_name = "gemini-3-pro-preview-new"
            self.model_name = "glm-4.7"
            #self.model_name = "Ark-deepseek-v3.2"

            self.max_tokens = 6144
            
            self.client = openai.AzureOpenAI(
                azure_endpoint=self.base_url,
                api_version=self.api_version,
                api_key=self.api_key,
                timeout=httpx.Timeout(timeout=300, connect=60),
            )

        print('USING MODEL:', self.model_name)

        # Load memory prompts from configuration
        self.config_loader = ConfigLoader()
        try:
            self.memory_prompts = self.config_loader.load_memory_prompts()
        except FileNotFoundError:
            print("Warning: Memory prompts configuration not found, using fallback prompts")
            self.memory_prompts = self._get_fallback_prompts()
    
    def create_chat_completion(
        self, 
        messages: List[Dict[str, Any]], 
        max_tokens: Optional[int] = None,
        retry = 15,
    ) -> Dict[str, Any]:
        """
        Create a chat completion for memory processing
        
        Args:
            messages: List of message dictionaries
            max_tokens: Optional max tokens override
            
        Returns:
            Response from the LLM
        """
        try:
            completion_args = {
                "model": self.model_name,
                "messages": messages,
                "max_tokens": max_tokens or self.max_tokens,
                "extra_headers": {"X-TT-LOGID": ""},
            }

            if 'gemini-3-' in self.model_name:
                completion_args.setdefault('extra_body', {})['thinking'] = {'thinking_level': 'low'}
            
            completion = self.client.chat.completions.create(**completion_args)
            
            # Convert to dictionary for easier handling
            return json.loads(completion.model_dump_json())
            
        except Exception as e:
            if ' length ' in str(e):
                raise
            print(f"(retry={retry}) Failed to create memory chat completion: {type(e)} {str(e)}")
            if retry>0:
                time.sleep(10)
                return self.create_chat_completion(messages, max_tokens, retry-1)
            else:
                return None
    
    def format_message(self, role: str, content: str) -> Dict[str, Any]:
        """
        Format a message for the memory LLM
        
        Args:
            role: Message role (system, user, assistant)
            content: Message content
            
        Returns:
            Formatted message dictionary
        """
        return {
            "role": role,
            "content": [
                {
                    "type": "text",
                    "text": content
                }
            ]
        }
    
    def extract_memories(self, conversation_messages: List[Dict[str, Any]], length_limited: int) -> List[Dict[str, Any]]:
        """
        Extract valuable memories from a conversation with metadata
        
        Args:
            conversation_messages: List of conversation messages
            
        Returns:
            List of extracted memory objects with content and metadata
            Format: [{"content": "memory text", "metadata": {"title": "...", "scope": "...", "tag": "..."}}]
        """
        # Analyze conversation content for diagnostics
        conversation_analysis = self._analyze_conversation_content(conversation_messages)
        
        # Format conversation for memory extraction
        conversation_text = self._format_conversation_for_extraction(conversation_messages, length_limited)
        
        # Use prompt from configuration
        system_prompt = self.memory_prompts.get('memory_extraction_prompt', self._get_fallback_extraction_prompt())

        messages = [
            self.format_message("system", system_prompt),
            self.format_message("user", f"Extract memories from this conversation:\n\n{conversation_text}")
        ]
        #print('!!', messages)
        
        try:
            response = self.create_chat_completion(messages)
            
            # Check if response is valid
            if not response or "choices" not in response or not response["choices"]:
                print("🔍 MEMORY EXTRACTION DIAGNOSTIC:")
                print(f"   - Response object: {response}")
                print(f"   - Response type: {type(response)}")
                print(f"   - Has 'choices' key: {'choices' in response if response else 'N/A'}")
                print("   - Possible causes: API error, network timeout, or service unavailable")
                print("   - Suggestion: Check LLM service status and API configuration")
                return []
            
            content = response["choices"][0]["message"]["content"]
            
            # Check if content is empty or None
            if not content:
                print("🔍 MEMORY EXTRACTION DIAGNOSTIC:")
                print(f"   - Full response: {response}")
                print(f"   - Content value: {repr(content)}")
                print(f"   - Content type: {type(content)}")
                print(f"   - Message structure: {response['choices'][0]['message']}")
                if 'usage' in response:
                    print(f"   - Token usage: {response['usage']}")
                print("   - Conversation Analysis:")
                for key, value in conversation_analysis.items():
                    print(f"     * {key}: {value}")
                print("   - Possible causes:")
                print("     * LLM refused to respond due to content policy")
                print("     * Model reached token limit before generating content")
                print("     * API returned success but with empty content")
                print("     * Model configuration issue")
                print("     * Conversation too short or lacks extractable information")
                print("   - Suggestion: Check the conversation content and model settings")
                return []
            
            # Extract text from content array if needed
            if isinstance(content, list):
                text_content = ""
                for item in content:
                    if item.get("type") == "text":
                        text_content += item.get("text", "")
                content = text_content
            
            # Clean and validate content before JSON parsing
            content = content.strip()
            if not content:
                print("🔍 MEMORY EXTRACTION DIAGNOSTIC:")
                print(f"   - Raw content before cleaning: {repr(response['choices'][0]['message']['content'])}")
                print(f"   - Content after strip(): {repr(content)}")
                print("   - Possible causes:")
                print("     * LLM returned only whitespace")
                print("     * Content was truncated during processing")
                print("   - Suggestion: Check if the conversation is too long or contains special characters")
                return []
            
            # Try to parse JSON response
            try:
                content = '[' + content.partition('[')[2].rpartition(']')[0] + ']'
                memories = json.loads(content)
                if isinstance(memories, list):
                    # Validate and normalize memory objects
                    validated_memories = []
                    for i, memory in enumerate(memories):
                        if isinstance(memory, str):
                            # Handle legacy format (string only) - convert to new format
                            validated_memory = {
                                "content": memory,
                                "title": "",
                            }
                            validated_memories.append(validated_memory)
                        elif isinstance(memory, dict) and "content" in memory:
                            # New format with metadata
                            title = memory.get("title", "")
                            validated_memory = {
                                "content": memory["content"],
                                "title": title,
                            }
                            validated_memories.append(validated_memory)
                        else:
                            print(f"Warning: Invalid memory format at index {i}: {memory}")
                            continue
                    
                    return validated_memories
                else:
                    print(f"Error extracting memories: Expected list, got {type(memories)}")
                    return []
            except json.JSONDecodeError:
                print('mem json decode failed:', content)
                return []
            
        except Exception as e:
            if ' length ' in str(e):
                return 'LENGTH_LIMIT'

            print(f"Error extracting memories: {e}")
            print(f"Exception type: {type(e).__name__}")
            return []
    
    def decide_memory_operation(self, new_memory: str, existing_memories: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Decide what operation to perform on a new memory and generate semantic metadata
        
        Args:
            new_memory: New memory to process
            existing_memories: List of existing similar memories
            
        Returns:
            Dictionary with operation decision and semantic metadata
        """
        if not existing_memories:
            # For new memories, use a simplified prompt to generate metadata along with ADD operation
            system_prompt = self.memory_prompts.get('memory_operation_single_prompt', self._get_fallback_operation_prompt())

            messages = [
                self.format_message("system", system_prompt),
                self.format_message("user", f"New memory: {new_memory}")
            ]
            
            try:
                response = self.create_chat_completion(messages, max_tokens=8192)
                
                if not response or "choices" not in response or not response["choices"]:
                    return {"operation": "ADD", "memory": new_memory, "reason": "fallback due to invalid response", "metadata": self._get_fallback_metadata()}
                
                content = response["choices"][0]["message"]["content"]
                if not content:
                    return {"operation": "ADD", "memory": new_memory, "reason": "fallback due to empty content", "metadata": self._get_fallback_metadata()}
                
                # Parse JSON response
                try:
                    decision = json.loads(content.strip())
                    
                    # Validate and ensure required fields
                    if not isinstance(decision, dict) or "operation" not in decision:
                        return {"operation": "ADD", "memory": new_memory, "reason": "fallback due to invalid structure", "metadata": self._get_fallback_metadata()}
                    
                    # Ensure required fields exist
                    if "memory" not in decision:
                        decision["memory"] = new_memory
                    if "reason" not in decision:
                        decision["reason"] = "processed successfully"
                    
                    # Ensure metadata exists and is valid
                    if "metadata" not in decision or not isinstance(decision["metadata"], dict):
                        decision["metadata"] = self._get_fallback_metadata()
                    else:
                        metadata = decision["metadata"]
                        if "title" not in metadata:
                            metadata["title"] = "Memory Entry"
                        if "scope" not in metadata or metadata["scope"] not in ["project", "user"]:
                            metadata["scope"] = "user"
                        if "tag" not in metadata or metadata["tag"] not in ["rule", "knowledge", "experience", "reflection", "process"]:
                            metadata["tag"] = "knowledge"
                    
                    return decision
                    
                except json.JSONDecodeError:
                    # Try to extract JSON from wrapped text
                    import re
                    json_match = re.search(r'\{.*\}', content, re.DOTALL)
                    if json_match:
                        try:
                            decision = json.loads(json_match.group())
                            if isinstance(decision, dict) and "operation" in decision:
                                # Apply same validation as above
                                if "memory" not in decision:
                                    decision["memory"] = new_memory
                                if "reason" not in decision:
                                    decision["reason"] = "extracted from wrapped content"
                                if "metadata" not in decision:
                                    decision["metadata"] = self._get_fallback_metadata()
                                return decision
                        except json.JSONDecodeError:
                            pass
                    
                    return {"operation": "ADD", "memory": new_memory, "reason": "fallback due to JSON parse error", "metadata": self._get_fallback_metadata()}
                    
            except Exception as e:
                print(f"Error in new memory processing: {e}")
                return {"operation": "ADD", "memory": new_memory, "reason": "fallback due to exception", "metadata": self._get_fallback_metadata()}
    
    def decide_memory_operations_batch(self, new_memories: List[Dict[str, Any]], existing_memories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Batch process multiple new memories against all existing memories in a single LLM call
        
        Args:
            new_memories: List of newly extracted memory objects with content and metadata
            existing_memories: All existing memories in the database
            
        Returns:
            List of operation decisions for each new memory
        """
        if not new_memories:
            return []
        
        # Format new memories with their pre-generated metadata
        new_memories_text = "\n".join([
            f"{i+1}. Content: {memory['content']}\n   Metadata: title=\"{memory['metadata']['title']}\", scope={memory['metadata']['scope']}, tag={memory['metadata']['tag']}"
            for i, memory in enumerate(new_memories)
        ])
        
        # Format existing memories
        if existing_memories:
            existing_text = "\n".join([
                f"ID: {mem['id']}, Content: {mem['content']}, Title: {mem.get('metadata', {}).get('title', 'N/A')}"
                for mem in existing_memories
            ])
        else:
            existing_text = "No existing memories"
        
        # Enhanced system prompt for batch processing
        batch_prompt_template = self.memory_prompts.get('memory_operation_batch_prompt', self._get_fallback_batch_prompt())
        system_prompt = batch_prompt_template.format(
            num_new_memories=len(new_memories),
            num_existing_memories=len(existing_memories)
        )

        messages = [
            self.format_message("system", system_prompt),
            self.format_message("user", f"New memories:\n{new_memories_text}\n\nExisting memories:\n{existing_text}")
        ]
        
        try:
            response = self.create_chat_completion(messages, max_tokens=8192)
            
            if not response or "choices" not in response or not response["choices"]:
                print("Error in batch memory processing: Empty or invalid LLM response")
                return self._get_fallback_batch_decisions(new_memories)
            
            content = response["choices"][0]["message"]["content"]
            if not content:
                print("Error in batch memory processing: Empty content from LLM")
                return self._get_fallback_batch_decisions(new_memories)
            
            # Parse JSON response
            try:
                decisions = json.loads(content.strip())
                
                if not isinstance(decisions, list):
                    print("Error in batch memory processing: Response is not a list")
                    return self._get_fallback_batch_decisions(new_memories)
                
                # Validate and ensure all decisions are present
                validated_decisions = []
                for i, memory_obj in enumerate(new_memories):
                    # Find decision for this memory index
                    decision = None
                    for d in decisions:
                        if d.get("memory_index") == i + 1:
                            decision = d
                            break
                    
                    # Get pre-generated metadata from extraction phase
                    extracted_metadata = memory_obj.get("metadata", self._get_fallback_metadata())
                    
                    if not decision:
                        # Create fallback decision for missing memory, using extracted metadata
                        decision = {
                            "memory_index": i + 1,
                            "operation": "ADD",
                            "memory": memory_obj.get("content", ""),
                            "reason": "fallback due to missing decision",
                            "metadata": extracted_metadata
                        }
                    else:
                        # Validate decision structure
                        if "memory" not in decision:
                            decision["memory"] = memory_obj.get("content", "")
                        if "reason" not in decision:
                            decision["reason"] = "processed successfully"
                        if "metadata" not in decision or not isinstance(decision["metadata"], dict):
                            # Use extracted metadata as fallback
                            decision["metadata"] = extracted_metadata
                        else:
                            # Prefer extracted metadata, but validate LLM-provided metadata
                            llm_metadata = decision["metadata"]
                            decision["metadata"] = {
                                "title": llm_metadata.get("title", extracted_metadata.get("title", "Memory Entry")),
                                "scope": llm_metadata.get("scope", extracted_metadata.get("scope", "user")),
                                "tag": llm_metadata.get("tag", extracted_metadata.get("tag", "knowledge"))
                            }
                            
                            # Validate metadata values
                            if decision["metadata"]["scope"] not in ["project", "user"]:
                                decision["metadata"]["scope"] = extracted_metadata.get("scope", "user")
                            if decision["metadata"]["tag"] not in ["rule", "knowledge", "experience", "reflection", "process"]:
                                decision["metadata"]["tag"] = extracted_metadata.get("tag", "knowledge")
                    
                    validated_decisions.append(decision)
                
                return validated_decisions
                
            except json.JSONDecodeError as json_err:
                print(f"Error in batch memory processing: JSON decode failed - {json_err}")
                print(f"Raw content (first 500 chars): {content[:500]}")
                
                # Try to extract JSON from content if it's wrapped in other text
                import re
                json_match = re.search(r'\[.*\]', content, re.DOTALL)
                if json_match:
                    try:
                        decisions = json.loads(json_match.group())
                        if isinstance(decisions, list):
                            print("Successfully extracted JSON array from wrapped content")
                            # Apply same validation as above
                            validated_decisions = []
                            for i, memory_obj in enumerate(new_memories):
                                decision = None
                                for d in decisions:
                                    if d.get("memory_index") == i + 1:
                                        decision = d
                                        break
                                
                                # Get pre-generated metadata from extraction phase
                                extracted_metadata = memory_obj.get("metadata", self._get_fallback_metadata())
                                
                                if not decision:
                                    decision = {
                                        "memory_index": i + 1,
                                        "operation": "ADD",
                                        "memory": memory_obj.get("content", ""),
                                        "reason": "fallback due to missing decision",
                                        "metadata": extracted_metadata
                                    }
                                else:
                                    # Ensure decision uses extracted metadata
                                    if "memory" not in decision:
                                        decision["memory"] = memory_obj.get("content", "")
                                    if "metadata" not in decision:
                                        decision["metadata"] = extracted_metadata
                                
                                validated_decisions.append(decision)
                            
                            return validated_decisions
                    except json.JSONDecodeError:
                        pass
                
                return self._get_fallback_batch_decisions(new_memories)
                
        except Exception as e:
            print(f"Error in batch memory processing: {e}")
            return self._get_fallback_batch_decisions(new_memories)
    
    def _get_fallback_batch_decisions(self, new_memories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Generate fallback decisions for batch processing when LLM fails"""
        decisions = []
        for i, memory_obj in enumerate(new_memories):
            # Use the pre-generated metadata from extraction phase
            metadata = memory_obj.get("metadata", self._get_fallback_metadata())
            decisions.append({
                "memory_index": i + 1,
                "operation": "ADD",
                "memory": memory_obj.get("content", ""),
                "reason": "fallback due to LLM processing error",
                "metadata": metadata
            })
        return decisions
        
        # Format existing memories for comparison
        existing_text = "\n".join([f"ID: {mem['id']}, Memory: {mem['content']}" for mem in existing_memories])
        
        # Enhanced system prompt that includes both operation decision and metadata generation
        system_prompt = """You are a memory management system. For each new memory, you need to:

1. **Decide the operation**: Compare the new memory with existing memories and choose:
   - ADD: If it's genuinely new information
   - UPDATE: If it should replace/update an existing memory (specify target_id)
   - DELETE: If an existing memory should be removed (specify target_id)
   - NOOP: If no action is needed

2. **Generate semantic metadata** for the memory content:
   - **title**: A concise, descriptive title (max 50 characters)
   - **scope**: Either "project" (repository/project-specific) or "user" (personal preferences)
   - **tag**: One of: "rule", "knowledge", "experience", "reflection", "process"

Respond ONLY with valid JSON in this exact format:
{
  "operation": "ADD|UPDATE|DELETE|NOOP",
  "memory": "final memory content (if ADD/UPDATE)",
  "target_id": "existing memory ID (if UPDATE/DELETE)",
  "reason": "brief explanation",
  "metadata": {
    "title": "Brief descriptive title",
    "scope": "project|user", 
    "tag": "rule|knowledge|experience|reflection|process"
  }
}"""

        messages = [
            self.format_message("system", system_prompt),
            self.format_message("user", f"New memory: {new_memory}\n\nExisting memories:\n{existing_text}")
        ]
        
        try:
            response = self.create_chat_completion(messages)
            
            # Check if response is valid
            if not response or "choices" not in response or not response["choices"]:
                print("Error deciding memory operation: Empty or invalid LLM response")
                return {"operation": "ADD", "memory": new_memory, "reason": "fallback to add due to invalid response"}
            
            content = response["choices"][0]["message"]["content"]
            
            # Check if content is empty or None
            if not content:
                print("Error deciding memory operation: Empty content from LLM")
                return {"operation": "ADD", "memory": new_memory, "reason": "fallback to add due to empty content"}
            
            # Extract text from content array if needed
            if isinstance(content, list):
                text_content = ""
                for item in content:
                    if item.get("type") == "text":
                        text_content += item.get("text", "")
                content = text_content
            
            # Clean and validate content before JSON parsing
            content = content.strip()
            if not content:
                print("Error deciding memory operation: Content is empty after cleaning")
                return {"operation": "ADD", "memory": new_memory, "reason": "fallback to add due to empty cleaned content"}
            
            # Try to parse JSON response
            try:
                decision = json.loads(content)
                
                # Validate decision structure
                if not isinstance(decision, dict) or "operation" not in decision:
                    print(f"Error deciding memory operation: Invalid decision structure - {decision}")
                    return {"operation": "ADD", "memory": new_memory, "reason": "fallback to add due to invalid decision structure", "metadata": self._get_fallback_metadata()}
                
                # Ensure required fields exist
                if "memory" not in decision:
                    decision["memory"] = new_memory
                if "reason" not in decision:
                    decision["reason"] = "processed successfully"
                
                # Ensure metadata exists, generate if missing
                if "metadata" not in decision or not decision["metadata"]:
                    decision["metadata"] = self._get_fallback_metadata()
                else:
                    # Validate metadata structure
                    metadata = decision["metadata"]
                    if not isinstance(metadata, dict):
                        decision["metadata"] = self._get_fallback_metadata()
                    else:
                        # Ensure all required metadata fields exist
                        if "title" not in metadata:
                            metadata["title"] = "Memory Entry"
                        if "scope" not in metadata or metadata["scope"] not in ["project", "user"]:
                            metadata["scope"] = "user"
                        if "tag" not in metadata or metadata["tag"] not in ["rule", "knowledge", "experience", "reflection", "process"]:
                            metadata["tag"] = "knowledge"
                
                return decision
                
            except json.JSONDecodeError as json_err:
                print(f"Error deciding memory operation: JSON decode failed - {json_err}")
                print(f"Raw content (first 200 chars): {content[:200]}")
                
                # Try to extract JSON from content if it's wrapped in other text
                import re
                json_match = re.search(r'\{.*\}', content, re.DOTALL)
                if json_match:
                    try:
                        decision = json.loads(json_match.group())
                        if isinstance(decision, dict) and "operation" in decision:
                            print("Successfully extracted JSON from wrapped content")
                            # Ensure required fields exist
                            if "memory" not in decision:
                                decision["memory"] = new_memory
                            if "reason" not in decision:
                                decision["reason"] = "extracted from wrapped content"
                            if "metadata" not in decision:
                                decision["metadata"] = self._get_fallback_metadata()
                            return decision
                    except json.JSONDecodeError:
                        pass
                
                return {"operation": "ADD", "memory": new_memory, "reason": "fallback to add due to JSON parse error", "metadata": self._get_fallback_metadata()}
            
        except Exception as e:
            print(f"Error deciding memory operation: {e}")
            print(f"Exception type: {type(e).__name__}")
            return {"operation": "ADD", "memory": new_memory, "reason": "fallback to add due to exception", "metadata": self._get_fallback_metadata()}
    
    def _get_fallback_prompts(self) -> Dict[str, str]:
        """Get fallback prompts when configuration file is not available"""
        return {
            'memory_extraction_prompt': self._get_fallback_extraction_prompt(),
            'memory_operation_prompt': self._get_fallback_operation_prompt(),
            'memory_search_context_template': self._get_fallback_context_template()
        }
    
    def _get_fallback_extraction_prompt(self) -> str:
        """Get fallback extraction prompt"""
        return """You are a memory extraction specialist. Your task is to extract valuable, long-term information from coding conversations that would be useful for future interactions.

Extract memories that include:
1. User preferences and coding style
2. Project-specific information and architecture
3. Important decisions and their rationale
4. Recurring patterns or workflows
5. Technical constraints or requirements
6. User's expertise level and learning goals

Format your response as a JSON list of memory strings. Each memory should be:
- Concise but informative (1-2 sentences)
- Self-contained and context-independent
- Focused on long-term valuable information
- Written in third person

Example format:
["User prefers using TypeScript for new projects", "Project uses React with Next.js framework", "User has experience with Docker containerization"]

If no valuable memories are found, return an empty list: []"""
    
    def _get_fallback_operation_prompt(self) -> str:
        """Fallback prompt for single memory operations when config is unavailable"""
        return """You are a memory management system. For this new memory, generate semantic metadata:

1. **title**: A concise, descriptive title (max 50 characters)
2. **scope**: Either "project" (repository/project-specific) or "user" (personal preferences)  
3. **tag**: One of: "rule", "knowledge", "experience", "reflection", "process"

Since there are no existing memories, the operation is ADD.

Respond ONLY with valid JSON in this exact format:
{
  "operation": "ADD",
  "memory": "the memory content",
  "reason": "new memory with no conflicts",
  "metadata": {
    "title": "Brief descriptive title",
    "scope": "project|user",
    "tag": "rule|knowledge|experience|reflection|process"
  }
}"""

    def _get_fallback_batch_prompt(self) -> str:
        """Fallback prompt for batch memory operations when config is unavailable"""
        return """You are a memory management system. Process {num_new_memories} new memories against {num_existing_memories} existing memories.

For EACH new memory, decide the operation and generate semantic metadata:

**Operations:**
- ADD: If it's genuinely new information
- UPDATE: If it should replace/update an existing memory (specify target_id)
- DELETE: If an existing memory should be removed (specify target_id)  
- NOOP: If no action is needed

**Metadata for each memory:**
- **title**: A concise, descriptive title (max 50 characters)
- **scope**: Either "project" (repository/project-specific) or "user" (personal preferences)
- **tag**: One of: "rule", "knowledge", "experience", "reflection", "process"

Respond ONLY with valid JSON array in this exact format:
[
  {{
    "memory_index": 1,
    "operation": "ADD|UPDATE|DELETE|NOOP",
    "memory": "final memory content (if ADD/UPDATE)",
    "target_id": "existing memory ID (if UPDATE/DELETE)",
    "reason": "brief explanation",
    "metadata": {{
      "title": "Brief descriptive title",
      "scope": "project|user",
      "tag": "rule|knowledge|experience|reflection|process"
    }}
  }},
  ...
]"""

    def _get_fallback_metadata_prompt(self) -> str:
        """Fallback prompt for metadata generation when config is unavailable"""
        return """You are a memory metadata generator. For each memory content, generate:

1. **title**: A concise, descriptive title (max 50 characters) that summarizes the memory
2. **scope**: Either "project" or "user" 
   - "project": Repository/project-specific knowledge, facts, or configurations
   - "user": User-specific preferences, habits, or personal choices
3. **tag**: One of these 5 categories:
   - "rule": Explicit, reusable user preferences from conversations
   - "knowledge": Repository/project global knowledge and stable facts
   - "experience": Transferable methodologies and operational essentials
   - "reflection": Non-transferable retrospectives/details bound to current task
   - "process": Current task objectives, subtasks, progress

Respond ONLY with valid JSON in this exact format:
{
  "title": "Brief descriptive title",
  "scope": "project|user",
  "tag": "rule|knowledge|experience|reflection|process"
}"""
    
    def _get_fallback_context_template(self) -> str:
        """Get fallback context template"""
        return """=== RELEVANT MEMORIES ===
{memories}
=== END MEMORIES ===

The above memories contain relevant information from previous conversations that may help you provide better assistance."""

    def _analyze_conversation_content(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze conversation content for diagnostic purposes"""
        analysis = {
            "total_messages": len(messages),
            "user_messages": 0,
            "assistant_messages": 0,
            "system_messages": 0,
            "total_chars": 0,
            "avg_message_length": 0,
            "has_tool_calls": False,
            "empty_messages": 0,
            "message_types": []
        }
        
        total_content_length = 0
        
        for msg in messages:
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            
            # Count by role
            if role == "user":
                analysis["user_messages"] += 1
            elif role == "assistant":
                analysis["assistant_messages"] += 1
            elif role == "system":
                analysis["system_messages"] += 1
            
            # Handle different content formats
            if isinstance(content, list):
                text_content = ""
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text":
                        text_content += item.get("text", "")
                content = text_content
            
            # Check for tool calls
            if role == "tool":
                analysis["has_tool_calls"] = True
            
            # Count content
            if content:
                content_length = len(str(content))
                total_content_length += content_length
                analysis["total_chars"] += content_length
            else:
                analysis["empty_messages"] += 1
            
            analysis["message_types"].append(f"{role}({len(str(content))} chars)")
        
        # Calculate averages
        if analysis["total_messages"] > 0:
            analysis["avg_message_length"] = total_content_length // analysis["total_messages"]
        
        return analysis

    def _format_conversation_for_extraction(self, messages, length_limited: int):
        ret = []

        len_limit = 999999 if length_limited<=0 else int(16000 / (2 ** length_limited))
        def limit_length(s):
            if length_limited and len(s) > len_limit:
                return s[:len_limit] + '...'
            else:
                return s

        for msg in messages:
            content = msg['content']
            if msg['role']=='system':
                tag = 'system'
            elif msg['role']=='user':
                tag = 'user'
            elif msg['role']=='assistant':
                tag = 'step'
            elif msg['role']=='tool':
                tag = 'result'
            else:
                raise ValueError(f'wtf msg role {msg["role"]}')

            ret.append(f'<{tag}>{limit_length(content)}</{tag}>')
            if msg['role']=='assistant' and msg.get('tool_calls', None):
                for tool_call in msg['tool_calls']:
                    tool_name = tool_call["function"]["name"]
                    #tool_arguments = json.loads(tool_call["function"].get("arguments", '""'))
                    tool_arguments = tool_call["function"].get("arguments", 'null')
                    ret.append(f'<call tool="{limit_length(tool_name)}">{limit_length(tool_arguments)}</call>')

        return '\n'.join(ret)
    
    def generate_memory_metadata(self, memory_content: str) -> Dict[str, str]:
        """
        Generate semantic metadata for a memory: title, scope, and tag
        
        Args:
            memory_content: The memory content to analyze
            
        Returns:
            Dictionary with title, scope, and tag
        """
        system_prompt = self.memory_prompts.get('memory_metadata_generation_prompt', self._get_fallback_metadata_prompt())

        messages = [
            self.format_message("system", system_prompt),
            self.format_message("user", f"Memory content: {memory_content}")
        ]
        
        try:
            response = self.create_chat_completion(messages, max_tokens=8192)
            
            if not response or "choices" not in response or not response["choices"]:
                return self._get_fallback_metadata()
            
            content = response["choices"][0]["message"]["content"]
            if not content:
                return self._get_fallback_metadata()
            
            # Parse JSON response
            try:
                metadata = json.loads(content.strip())
                
                # Validate required fields
                if not all(key in metadata for key in ["title", "scope", "tag"]):
                    return self._get_fallback_metadata()
                
                # Validate scope values
                if metadata["scope"] not in ["project", "user"]:
                    metadata["scope"] = "user"  # Default fallback
                
                # Validate tag values
                valid_tags = ["rule", "knowledge", "experience", "reflection", "process"]
                if metadata["tag"] not in valid_tags:
                    metadata["tag"] = "knowledge"  # Default fallback
                
                # Ensure title is not too long
                if len(metadata["title"]) > 50:
                    metadata["title"] = metadata["title"][:47] + "..."
                
                return metadata
                
            except json.JSONDecodeError:
                # Try to extract JSON from wrapped text
                try:
                    start = content.find('{')
                    end = content.rfind('}') + 1
                    if start >= 0 and end > start:
                        json_str = content[start:end]
                        metadata = json.loads(json_str)
                        
                        # Apply same validation as above
                        if not all(key in metadata for key in ["title", "scope", "tag"]):
                            return self._get_fallback_metadata()
                        
                        if metadata["scope"] not in ["project", "user"]:
                            metadata["scope"] = "user"
                        
                        valid_tags = ["rule", "knowledge", "experience", "reflection", "process"]
                        if metadata["tag"] not in valid_tags:
                            metadata["tag"] = "knowledge"
                        
                        if len(metadata["title"]) > 50:
                            metadata["title"] = metadata["title"][:47] + "..."
                        
                        return metadata
                    else:
                        return self._get_fallback_metadata()
                except:
                    return self._get_fallback_metadata()
            
        except Exception as e:
            print(f"Error generating memory metadata: {e}")
            return self._get_fallback_metadata()
    
    def _get_fallback_metadata(self) -> Dict[str, str]:
        """Fallback metadata when LLM generation fails"""
        return {
            "title": "Memory Entry",
            "scope": "user", 
            "tag": "knowledge"
        }