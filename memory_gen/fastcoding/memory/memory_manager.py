"""
Memory Manager for long-term memory functionality
Uses Chroma as vector database for semantic search
"""

import os
import json
import uuid
import asyncio
import threading
from datetime import datetime
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor

try:
    import chromadb
    from chromadb.config import Settings
    from chromadb.utils import embedding_functions
    CHROMA_AVAILABLE = True
except ImportError:
    chromadb = None
    embedding_functions = None
    CHROMA_AVAILABLE = False

from .memory_llm_client import MemoryLLMClient


def normalize_similarity(distance: float) -> float:
    """
    Normalize distance to similarity score in range [0, 1]
    
    Uses exponential decay function: similarity = exp(-k * distance)
    where k controls the decay rate
    
    Args:
        distance: Vector distance (0 = perfect match, higher = less similar)
        
    Returns:
        Similarity score between 0 and 1
    """
    import math
    # Use exponential decay with k=2 for smooth falloff
    # distance=0 -> similarity=1.0 (perfect match)
    # distance=0.5 -> similarity≈0.37
    # distance=1.0 -> similarity≈0.14
    # distance=2.0 -> similarity≈0.02
    return math.exp(-2.0 * distance)


class MemoryManager:
    """
    Sidecar memory manager for long-term memory functionality
    Handles extraction, storage, and retrieval of memories
    """
    
    def __init__(self, user_id: str, workspace_path: str = None, memory_dir: str = None, main_llm_client=None):
        """
        Initialize the memory manager
        
        Args:
            user_id: Unique identifier for the user
            workspace_path: Path to the workspace/project directory
            memory_dir: Directory to store memory database (optional)
            main_llm_client: Main LLM client to share configuration with
        """
        self.user_id = user_id
        self.workspace_path = workspace_path or os.getcwd()
        self.memory_dir = memory_dir or os.path.join(os.getcwd(), "memory_db")
        
        # Generate unique scope identifier based on user + workspace
        self.scope_id = self._generate_scope_id(user_id, self.workspace_path)
        
        # Initialize LLM client for memory operations
        self.llm_client = MemoryLLMClient(main_llm_client)
        
        # Initialize Chroma client
        self.chroma_client = None
        self.collection = None
        self._init_chroma()
        
        # Thread pool for async operations
        self.executor = ThreadPoolExecutor(max_workers=2)
        
        # Memory metadata
        self.session_id = str(uuid.uuid4())
        self.conversation_count = 0
    
    def _generate_scope_id(self, user_id: str, workspace_path: str) -> str:
        """
        Generate unique scope identifier based on user_id and workspace_path
        
        Args:
            user_id: User identifier
            workspace_path: Absolute path to workspace
            
        Returns:
            Unique scope identifier for this user+workspace combination
        """
        import hashlib
        
        # Normalize workspace path to absolute path
        normalized_workspace = os.path.abspath(workspace_path)
        
        # Create unique identifier combining user and workspace
        scope_string = f"{user_id}:{normalized_workspace}"
        
        # Generate hash for collection name (Chroma has naming restrictions)
        scope_hash = hashlib.md5(scope_string.encode()).hexdigest()[:16]
        
        return f"mem_{user_id}_{scope_hash}"
    
    def _init_chroma(self):
        """Initialize Chroma vector database"""
        if not CHROMA_AVAILABLE:
            print("Warning: chromadb not installed. Memory functionality will be limited.")
            return
        
        try:
            # Create memory directory if it doesn't exist
            os.makedirs(self.memory_dir, exist_ok=True)
            
            # Initialize Chroma client with persistent storage
            self.chroma_client = chromadb.PersistentClient(
                path=self.memory_dir,
                settings=Settings(
                    anonymized_telemetry=False,
                    allow_reset=True
                )
            )
            
            # Create multilingual embedding function
            # multilingual_ef = self._create_multilingual_embedding_function()
            
            # Create default embedding function
            default_ef = embedding_functions.DefaultEmbeddingFunction()

            
            # Get or create collection for this user+workspace scope
            collection_name = self.scope_id
            try:
                self.collection = self.chroma_client.get_collection(collection_name)
                print(f"Using existing collection: {collection_name}")
            except:
                self.collection = self.chroma_client.create_collection(
                    name=collection_name,
                    embedding_function=default_ef,
                    metadata={
                        "description": f"Long-term memories for user {self.user_id} in workspace {self.workspace_path}",
                        "user_id": self.user_id,
                        "workspace_path": self.workspace_path,
                        "scope_id": self.scope_id,
                        "embedding_model": "all-MiniLM-L6-v2"
                    }
                )
                print(f"Created new multilingual collection: {collection_name}")
            
            print(f"Memory system initialized for user: {self.user_id}")
            print(f"Memory scope: {self.scope_id} (workspace: {os.path.basename(self.workspace_path)})")
            
        except Exception as e:
            print(f"Error initializing Chroma: {e}")
            self.chroma_client = None
            self.collection = None
    
    def _create_multilingual_embedding_function(self):
        """Create multilingual embedding function using ChromaDB default embedding model"""
        try:
            # Use ChromaDB's default embedding function (all-MiniLM-L6-v2)
            # This is faster and doesn't require pre-downloading models
            multilingual_ef = embedding_functions.DefaultEmbeddingFunction()
            print(f"✅ Using ChromaDB default embedding model: all-MiniLM-L6-v2")
            return multilingual_ef
            
        except Exception as e:
            print(f"⚠️  Error creating default embedding function: {e}")
            return None
    
    def start_conversation(self) -> str:
        """
        Start a new conversation and return conversation ID
        
        Returns:
            Conversation ID for this interaction
        """
        self.conversation_count += 1
        conversation_id = f"{self.session_id}_{self.conversation_count}"
        return conversation_id
    
    def search_relevant_memories(self, query: str, limit: int = 3) -> List[Dict[str, Any]]:
        """
        Search for memories relevant to the current query
        
        Args:
            query: User query to search memories for
            limit: Maximum number of memories to return
            
        Returns:
            List of relevant memories
        """
        if not self.collection:
            return []
        
        try:
            # Search for similar memories
            results = self.collection.query(
                query_texts=[query],
                n_results=limit,
                include=["documents", "metadatas", "distances"]
            )
            
            memories = []
            memory_ids_to_update = []  # Track which memories to update usage count
            
            if results["documents"] and results["documents"][0]:
                for i, doc in enumerate(results["documents"][0]):
                    distance = results["distances"][0][i] if results["distances"] else 1.0
                    # Use normalized similarity function for better distribution
                    similarity = normalize_similarity(distance)
                    
                    # Get memory ID and metadata
                    memory_id = results["ids"][0][i] if results["ids"] else None
                    metadata = results["metadatas"][0][i] if results["metadatas"] else {}
                    
                    memory = {
                        "id": memory_id,
                        "content": doc,
                        "metadata": metadata,
                        "similarity": similarity
                    }
                    memories.append(memory)
                    
                    # Track this memory for usage count update
                    if memory_id:
                        memory_ids_to_update.append((memory_id, metadata))
            
            # Update usage count for retrieved memories
            self._update_usage_counts(memory_ids_to_update)
            
            return memories
            
        except Exception as e:
            print(f"Error searching memories: {e}")
            return []
    
    def _update_usage_counts(self, memory_ids_and_metadata: List[tuple]):
        """
        Update usage count for retrieved memories
        
        Args:
            memory_ids_and_metadata: List of tuples (memory_id, metadata)
        """
        if not self.collection or not memory_ids_and_metadata:
            return
        
        try:
            for memory_id, existing_metadata in memory_ids_and_metadata:
                # Increment usage count
                current_usage = existing_metadata.get("usage_count", 0)
                updated_metadata = existing_metadata.copy()
                updated_metadata["usage_count"] = current_usage + 1
                
                # Update the memory metadata
                self.collection.update(
                    ids=[memory_id],
                    metadatas=[updated_metadata]
                )
                
        except Exception as e:
            print(f"Error updating usage counts: {e}")
    
    def process_conversation_async(self, conversation_messages: List[Dict[str, Any]], conversation_id: str):
        """
        Asynchronously process a conversation for memory extraction and updates
        
        Args:
            conversation_messages: Messages from the conversation
            conversation_id: Unique conversation identifier
        """
        # Submit to thread pool for async processing
        future = self.executor.submit(self._process_conversation_sync, conversation_messages, conversation_id)
        return future
    
    def _process_conversation_sync(self, conversation_messages: List[Dict[str, Any]], conversation_id: str):
        """
        Synchronously process conversation for memory operations using batch processing
        
        Args:
            conversation_messages: Messages from the conversation
            conversation_id: Unique conversation identifier
        """
        try:
            print(f"Processing memories for conversation: {conversation_id}")
            
            # Extract memories from conversation
            extracted_memories = self.llm_client.extract_memories(conversation_messages)
            
            if not extracted_memories:
                print("No memories extracted from this conversation")
                return
            
            # Get all existing memories for comprehensive comparison
            all_existing_memories = self.get_all_memories()
            
            # Batch process all extracted memories at once
            self._process_memories_batch(extracted_memories, all_existing_memories, conversation_id)
            
            print(f"Completed memory processing for conversation: {conversation_id}")
            
        except Exception as e:
            print(f"Error processing conversation memories: {e}")
    
    def _process_memories_batch(self, extracted_memories: List[Dict[str, Any]], all_existing_memories: List[Dict[str, Any]], conversation_id: str):
        """
        Batch process multiple extracted memories against all existing memories
        
        Args:
            extracted_memories: List of newly extracted memory objects with content and metadata
            all_existing_memories: All existing memories in the database
            conversation_id: Conversation identifier
        """
        if not self.collection or not extracted_memories:
            return
        
        try:
            print(f"🔄 Batch processing {len(extracted_memories)} memories against {len(all_existing_memories)} existing memories")
            
            # Call LLM once to process all memories together
            batch_decisions = self.llm_client.decide_memory_operations_batch(
                extracted_memories, 
                all_existing_memories
            )
            
            # Execute the decisions
            for decision in batch_decisions:
                operation = decision.get("operation", "ADD")
                semantic_metadata = decision.get("metadata", {})
                
                if operation == "ADD":
                    self._add_memory(decision.get("memory", ""), conversation_id, semantic_metadata)
                elif operation == "UPDATE":
                    self._update_memory(decision.get("target_id"), decision.get("memory", ""), conversation_id, semantic_metadata)
                elif operation == "DELETE":
                    self._delete_memory(decision.get("target_id"))
                # NOOP - do nothing
                
                print(f"Memory operation: {operation} - {decision.get('reason', '')}")
                
        except Exception as e:
            print(f"Error in batch memory processing: {e}")
            # Fallback to individual processing if batch fails
            print("Falling back to individual memory processing...")
            for memory_text in extracted_memories:
                self._process_single_memory(memory_text, conversation_id)
    
    def _process_single_memory(self, memory_text: str, conversation_id: str):
        """
        Process a single memory through the ADD/UPDATE/DELETE/NOOP pipeline
        
        Args:
            memory_text: Memory text to process
            conversation_id: Conversation identifier
        """
        if not self.collection:
            return
        
        try:
            # Search for similar existing memories
            similar_memories = self._search_similar_memories(memory_text)
            
            # Decide what operation to perform
            decision = self.llm_client.decide_memory_operation(memory_text, similar_memories)
            
            operation = decision.get("operation", "ADD")
            semantic_metadata = decision.get("metadata", {})
            
            if operation == "ADD":
                self._add_memory(decision.get("memory", memory_text), conversation_id, semantic_metadata)
            elif operation == "UPDATE":
                self._update_memory(decision.get("target_id"), decision.get("memory", memory_text), conversation_id, semantic_metadata)
            elif operation == "DELETE":
                self._delete_memory(decision.get("target_id"))
            # NOOP - do nothing
            
            print(f"Memory operation: {operation} - {decision.get('reason', '')}")
            
        except Exception as e:
            print(f"Error processing single memory: {e}")
    
    def _search_similar_memories(self, memory_text: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Search for memories similar to the given text"""
        if not self.collection:
            return []
        
        try:
            results = self.collection.query(
                query_texts=[memory_text],
                n_results=limit,
                include=["documents", "metadatas", "distances"]
            )
            
            similar_memories = []
            if results["documents"] and results["documents"][0]:
                for i, doc in enumerate(results["documents"][0]):
                    # Only include memories with reasonable similarity
                    distance = results["distances"][0][i] if results["distances"] else 1.0
                    if distance < 0.7:  # Similarity threshold
                        memory = {
                            "id": results["ids"][0][i] if results["ids"] else str(i),
                            "content": doc,
                            "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                            "distance": distance
                        }
                        similar_memories.append(memory)
            
            return similar_memories
            
        except Exception as e:
            print(f"Error searching similar memories: {e}")
            return []
    
    def _add_memory(self, memory_text: str, conversation_id: str, semantic_metadata: Dict[str, str] = None):
        """Add a new memory to the collection with semantic metadata"""
        if not self.collection:
            return
        
        try:
            memory_id = str(uuid.uuid4())
            current_time = datetime.now().isoformat()
            
            # Use provided semantic metadata or generate fallback
            if not semantic_metadata:
                semantic_metadata = {
                    "title": "Memory Entry",
                    "scope": "user",
                    "tag": "knowledge"
                }
            
            metadata = {
                "conversation_id": conversation_id,
                "session_id": self.session_id,
                "user_id": self.user_id,
                "created_at": current_time,
                "last_modified_at": current_time,  # Initially same as created_at
                "usage_count": 0,  # Initialize usage count to 0
                "type": "extracted",
                # New semantic fields
                "title": semantic_metadata.get("title", "Memory Entry"),
                "scope": semantic_metadata.get("scope", "user"),
                "tag": semantic_metadata.get("tag", "knowledge")
            }
            
            self.collection.add(
                documents=[memory_text],
                metadatas=[metadata],
                ids=[memory_id]
            )
            
            print(f"Added memory: {memory_text[:50]}...")
            print(f"  Title: {metadata['title']}")
            print(f"  Scope: {metadata['scope']}, Tag: {metadata['tag']}")
            
        except Exception as e:
            print(f"Error adding memory: {e}")
    
    def _update_memory(self, memory_id: str, new_content: str, conversation_id: str, semantic_metadata: Dict[str, str] = None):
        """Update an existing memory with refreshed semantic metadata"""
        if not self.collection or not memory_id:
            return
        
        try:
            # First, get the existing memory to preserve its metadata
            existing = self.collection.get(ids=[memory_id], include=["metadatas"])
            if not existing["metadatas"] or not existing["metadatas"][0]:
                print(f"Warning: Could not find existing metadata for memory {memory_id}")
                return
            
            # Preserve existing metadata and update specific fields
            existing_metadata = existing["metadatas"][0]
            current_time = datetime.now().isoformat()
            
            # Use provided semantic metadata or preserve existing
            if not semantic_metadata:
                semantic_metadata = {
                    "title": existing_metadata.get("title", "Memory Entry"),
                    "scope": existing_metadata.get("scope", "user"),
                    "tag": existing_metadata.get("tag", "knowledge")
                }
            
            # Update metadata while preserving existing fields
            updated_metadata = existing_metadata.copy()
            updated_metadata.update({
                "conversation_id": conversation_id,
                "session_id": self.session_id,
                "user_id": self.user_id,
                "last_modified_at": current_time,  # Update last modified time
                "type": "updated",
                # Update semantic fields with new content analysis
                "title": semantic_metadata.get("title", existing_metadata.get("title", "Memory Entry")),
                "scope": semantic_metadata.get("scope", existing_metadata.get("scope", "user")),
                "tag": semantic_metadata.get("tag", existing_metadata.get("tag", "knowledge"))
            })
            
            self.collection.update(
                ids=[memory_id],
                documents=[new_content],
                metadatas=[updated_metadata]
            )
            
            print(f"Updated memory {memory_id}: {new_content[:50]}...")
            print(f"  Title: {updated_metadata['title']}")
            print(f"  Scope: {updated_metadata['scope']}, Tag: {updated_metadata['tag']}")
            
        except Exception as e:
            print(f"Error updating memory: {e}")
    
    def _delete_memory(self, memory_id: str):
        """Delete a memory from the collection"""
        if not self.collection or not memory_id:
            return
        
        try:
            self.collection.delete(ids=[memory_id])
            print(f"Deleted memory: {memory_id}")
            
        except Exception as e:
            print(f"Error deleting memory: {e}")
    
    def get_all_memories(self) -> List[Dict[str, Any]]:
        """Get all memories for the current user"""
        if not self.collection:
            return []
        
        try:
            results = self.collection.get(
                include=["documents", "metadatas"]
            )
            
            memories = []
            if results["documents"]:
                for i, doc in enumerate(results["documents"]):
                    memory = {
                        "id": results["ids"][i] if results["ids"] else str(i),
                        "content": doc,
                        "metadata": results["metadatas"][i] if results["metadatas"] else {}
                    }
                    memories.append(memory)
            
            return memories
            
        except Exception as e:
            print(f"Error getting all memories: {e}")
            return []
    
    def reset_memories(self):
        """Reset all memories in the current user+workspace scope"""
        if not self.collection:
            print("No memory collection available")
            return
        
        try:
            # Get all memories in current scope
            all_memories = self.collection.get()
            if all_memories["ids"]:
                memory_count = len(all_memories["ids"])
                
                # Delete all documents in the collection
                self.collection.delete(ids=all_memories["ids"])
                
                print(f"✅ Reset complete: Deleted {memory_count} memories")
                print(f"   User: {self.user_id}")
                print(f"   Workspace: {os.path.basename(self.workspace_path)}")
                print(f"   Scope: {self.scope_id}")
            else:
                print("No memories to delete in current scope")
        except Exception as e:
            print(f"Error resetting memories: {e}")
    
    def get_scope_info(self) -> Dict[str, Any]:
        """Get information about current memory scope"""
        return {
            "user_id": self.user_id,
            "workspace_path": self.workspace_path,
            "workspace_name": os.path.basename(self.workspace_path),
            "scope_id": self.scope_id,
            "memory_dir": self.memory_dir
        }
    
    def shutdown(self):
        """Shutdown the memory manager and cleanup resources"""
        if self.executor:
            self.executor.shutdown(wait=True)
        print("Memory manager shutdown complete")