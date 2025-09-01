import time
import gc  # Add garbage collection import
#import hide_console  # This will hide all console windows
import os
import json
import wx
import wx.lib.scrolledpanel as scrolled
import wx.lib.newevent
import threading
import shutil
import requests
import sys
import traceback
import wx
import time
import subprocess
import platform
import signal
import zipfile
import tarfile
import atexit
import re
import select
import importlib
import uuid
import tempfile
import time
import tiktoken  # Add tiktoken for token counting

# Try to import platformdirs for stable data paths
try:
    from platformdirs import user_data_dir
    PLATFORMDIRS_AVAILABLE = True
except ImportError:
    PLATFORMDIRS_AVAILABLE = False
    # Fallback function if platformdirs is not available
    def user_data_dir(appname, appauthor=None, version=None, roaming=False, ensure_exists=False):
        """Fallback implementation for user data directory"""
        if platform.system() == "Windows":
            base_path = os.path.join(os.environ.get('APPDATA', ''), appname)
        elif platform.system() == "Darwin":  # macOS
            base_path = os.path.join(os.path.expanduser('~/Library/Application Support'), appname)
        else:  # Linux and others
            base_path = os.path.join(os.path.expanduser('~/.local/share'), appname)
        
        if ensure_exists:
            os.makedirs(base_path, exist_ok=True)
        return base_path

# Try to import psutil for memory monitoring (optional)
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

# Define stable data paths for documents and Neo4j database
DATA_PATH = user_data_dir("RAG Assistant", "YourOrg", ensure_exists=True)
DOCS_DIR = os.path.join(DATA_PATH, "Documents")
DB_ROOT = os.path.join(DATA_PATH, "Neo4jDB")

# Create stable data directories if they don't exist
os.makedirs(DOCS_DIR, exist_ok=True)
os.makedirs(DB_ROOT, exist_ok=True)
os.makedirs(os.path.join(DATA_PATH, "Prompts"), exist_ok=True)

# Define a function to check if a package is installed
def check_package_installed(package_name):
    try:
        importlib.import_module(package_name)
        return True
    except ImportError:
        return False

# Special function to ensure Google packages are installed correctly
def ensure_google_packages():
    """Ensure all required Google packages are installed with the correct versions"""
    try:
        # Check if google packages are already installed
        if check_package_installed("google.generativeai"):
            print("Google Generative AI package is already installed")
            return True
            
        print("Installing Google packages...")
        packages = [
            "protobuf>=4.23.0",
            "google-api-python-client",
            "google-api-core",
            "google-cloud-core",
            "google-generativeai>=0.3.0"
        ]
        
        # Install packages one by one to better handle errors
        for package in packages:
            try:
                print(f"Installing {package}...")
                subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", package])
                print(f"{package} installed successfully")
            except Exception as e:
                print(f"Error installing {package}: {e}")
                
        # Install LangChain integration packages
        langchain_packages = [
            "langchain-google-genai",
            "langchain_google_genai"
        ]
        
        for package in langchain_packages:
            try:
                print(f"Installing {package}...")
                subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", package])
                print(f"{package} installed successfully")
            except Exception as e:
                print(f"Error installing {package}: {e}")
        
        # Verify installation by importing
        try:
            import google.generativeai
            print("Google packages installed and verified successfully")
            return True
        except ImportError as e:
            print(f"Failed to import Google packages after installation: {e}")
            return False
            
    except Exception as e:
        print(f"Error ensuring Google packages: {e}")
        return False

# Try to install Google packages at startup
ensure_google_packages()

# Token profiles for different modes
TOKEN_PROFILES = {
    "Quick": {
        "input_budget": 3000,
        "output_budget": 1500,
        "reserve": 800
    },
    "Standard": {
        "input_budget": 12000,
        "output_budget": 3000,
        "reserve": 1500
    },
    "Deep": {
        "input_budget": 40000,
        "output_budget": 10000,
        "reserve": 2500
    }
}

# Default token mode
DEFAULT_TOKEN_MODE = "Standard"

# Retry configuration for LLM calls
import random
import time

def retry_with_backoff(max_retries=3, base_delay=1, max_delay=60, backoff_factor=2, jitter=True):
    """Decorator for retrying functions with exponential backoff and jitter"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt == max_retries:
                        # Last attempt failed, re-raise the exception
                        raise last_exception
                    
                    # Calculate delay with exponential backoff
                    delay = min(base_delay * (backoff_factor ** attempt), max_delay)
                    
                    # Add jitter if enabled
                    if jitter:
                        delay = delay * (0.5 + random.random() * 0.5)
                    
                    # Check if it's a retryable error (429, 503, etc.)
                    error_str = str(e).lower()
                    if any(code in error_str for code in ['429', '503', 'rate limit', 'too many requests', 'service unavailable']):
                        log_message(f"Retryable error on attempt {attempt + 1}/{max_retries + 1}: {str(e)}. Retrying in {delay:.2f}s...")
                        time.sleep(delay)
                    else:
                        # Non-retryable error, re-raise immediately
                        raise last_exception
            
            # This should never be reached, but just in case
            raise last_exception
        return wrapper
    return decorator

# Conditionally import fcntl as it's only available on Unix-like systems
try:
    import fcntl
    FCNTL_AVAILABLE = True
except ImportError:
    FCNTL_AVAILABLE = False
from pathlib import Path

# Add detailed startup logging
def log_message(message, is_error=False):
    """
    Logs a message to the console with optional error formatting.
    """
    if is_error:
        print(f"\033[91m[ERROR] {message}\033[0m")  # Red text for errors
    else:
        print(f"\033[92m[INFO] {message}\033[0m")   # Green text for info

def get_memory_usage():
    """Get current memory usage information"""
    try:
        if PSUTIL_AVAILABLE:
            process = psutil.Process()
            memory_info = process.memory_info()
            return {
                'rss': memory_info.rss / 1024 / 1024,  # MB
                'vms': memory_info.vms / 1024 / 1024,  # MB
                'percent': process.memory_percent()
            }
        else:
            return {'rss': 'N/A', 'vms': 'N/A', 'percent': 'N/A'}
    except Exception as e:
        return {'error': str(e)}

def log_memory_usage(context=""):
    """Log current memory usage"""
    memory = get_memory_usage()
    if 'error' not in memory:
        log_message(f"MEMORY USAGE {context}: RSS={memory['rss']:.1f}MB, VMS={memory['vms']:.1f}MB, {memory['percent']:.1f}%")
    else:
        log_message(f"MEMORY USAGE {context}: {memory['error']}")

def force_garbage_collection():
    """Force garbage collection and log memory before/after"""
    memory_before = get_memory_usage()
    log_message(f"GARBAGE COLLECTION: Before - RSS={memory_before.get('rss', 'N/A')}MB")
    
    # Force garbage collection
    collected = gc.collect()
    
    memory_after = get_memory_usage()
    log_message(f"GARBAGE COLLECTION: After - RSS={memory_after.get('rss', 'N/A')}MB, Collected {collected} objects")

# Determine application path
def get_app_path():
    """Get the application path (for non-data files like JRE, config, etc.)"""
    if getattr(sys, 'frozen', False):
        # We're running in a bundle
        base_path = os.path.dirname(sys.executable)
        # For macOS bundle
        if platform.system() == "Darwin" and ".app/Contents/MacOS" in base_path:
            # If we're in a .app bundle on macOS, we may need to adjust path
            potential_paths = [
                base_path,  # /path/to/app.app/Contents/MacOS
                os.path.dirname(os.path.dirname(base_path)),  # /path/to/app.app
                os.environ.get("RA_APP_PATH", ""),  # From hook-app.py
                os.environ.get("RA_RESOURCES_PATH", ""),  # From hook-macos-paths.py
                os.getcwd()  # Last resort - current directory
            ]
            # Use the first valid path that has necessary files
            for path in potential_paths:
                if path and os.path.isdir(path):
                    # Check for config.json or other app files (not data files)
                    if (os.path.exists(os.path.join(path, "config.json")) or 
                        os.path.exists(os.path.join(path, "jre")) or
                        os.path.exists(os.path.join(path, ".env"))):
                        return path
    else:
        # We're running in a development environment
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    return base_path

# Set application path
APP_PATH = get_app_path()

# Function to load environment variables from .env file
def load_env_variables():
    """Load environment variables from .env file if it exists"""
    env_path = os.path.join(APP_PATH, ".env")
    try:
        if os.path.exists(env_path):
            log_message("Loading environment variables from .env file")
            with open(env_path, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        key, value = line.split('=', 1)
                        os.environ[key.strip()] = value.strip()
                        log_message(f"Loaded environment variable: {key.strip()}")
    except Exception as e:
        log_message(f"Error loading environment variables: {str(e)}", True)

# Load environment variables at startup
load_env_variables()

# Add new imports for RAG/GraphRAG
import time
import hashlib
from typing import List, Dict, Optional, Tuple, Union, Any

# XLSX batch chunking configuration
XLSX_BATCH_SIZE = 10  # Number of rows per chunk (configurable)

# Token counting and advanced RAG functions
def count_tokens(text, model="gpt-4o-mini"):
    """Count tokens in text using tiktoken"""
    try:
        enc = tiktoken.encoding_for_model(model)
    except:
        enc = tiktoken.get_encoding("cl100k_base")
    return len(enc.encode(text))

def summarize_text(text, llm, max_tokens=400):
    """Summarize text using LLM"""
    try:
        prompt = f"Summarize the following text in {max_tokens} tokens or less:\n\n{text}"
        response = llm.generate_streaming(prompt)
        return "".join(response)
    except Exception as e:
        log_message(f"Error summarizing text: {str(e)}", True)
        return text[:max_tokens]  # Fallback to truncation

def get_selected_document_ids(app_instance):
    """Get the document IDs of user-selected documents from the UI"""
    selected_doc_ids = set()
    
    try:
        # Get selected documents from UI checkboxes
        for child in app_instance.doc_panel.GetChildren():
            for grandchild in child.GetChildren():
                if isinstance(grandchild, wx.CheckBox) and grandchild.GetValue():
                    filename = grandchild.GetLabel()
                    # Convert filename to document_id format using the same hash method as in upload
                    import hashlib
                    doc_id = hashlib.md5(filename.encode()).hexdigest()
                    selected_doc_ids.add(doc_id)
                    
                    # For XLSX files, also include all batch-level document IDs
                    if filename in app_instance.xlsx_metadata:
                        xlsx_metadata_list = app_instance.xlsx_metadata[filename]
                        # Calculate how many batches we have
                        num_batches = (len(xlsx_metadata_list) + XLSX_BATCH_SIZE - 1) // XLSX_BATCH_SIZE
                        for batch_num in range(1, num_batches + 1):
                            batch_doc_id = f"{doc_id}_batch_{batch_num}"
                            selected_doc_ids.add(batch_doc_id)
                            log_message(f"[FILTER] Added XLSX batch document ID: {batch_doc_id}")
        
        log_message(f"[FILTER] Selected document IDs: {selected_doc_ids}")
        return selected_doc_ids
    except Exception as e:
        log_message(f"Error getting selected document IDs: {str(e)}", True)
        return set()

def get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000, model="gpt-4o-mini", selected_doc_ids=None):
    """Get the best chunks using both vector and graph search with intelligent reranking - UNIVERSAL PIPELINE with document filtering"""
    all_chunks = []
    
    # If no document filter is provided, get all selected documents from UI
    if selected_doc_ids is None:
        try:
            app = wx.GetApp()
            if app:
                selected_doc_ids = get_selected_document_ids(app)
            else:
                selected_doc_ids = set()
        except:
            selected_doc_ids = set()
    
    log_message(f"[FILTER] Filtering chunks by selected documents: {selected_doc_ids}")
    
    # If no documents are selected, return empty result with clear message
    if selected_doc_ids is not None and len(selected_doc_ids) == 0:
        log_message("[FILTER] No documents selected - returning empty result")
        return []
    
    # Get vector search results (most semantically similar) - WITH DOCUMENT FILTERING
    try:
        if neo4j_manager.vector_store:
            # Remove hardcoded limit - get all available chunks with document filtering
            filter_dict = {"document_id": list(selected_doc_ids)} if selected_doc_ids else None
            vector_chunks = neo4j_manager.vector_store.similarity_search(query, k=max_chunks, filter_dict=filter_dict)
            log_message(f"[VECTOR] Raw vector chunks: {len(vector_chunks)}")
            
            for chunk in vector_chunks:
                try:
                    title = chunk.metadata.get("title", "Unknown")
                    doc_id = chunk.metadata.get("document_id", "unknown")
                    content = chunk.page_content if hasattr(chunk, 'page_content') else str(chunk)
                    
                    # Document filtering is now handled by the vector store itself
                    
                    # Enhanced content processing based on research
                    if content and len(content.strip()) > 10:
                        # Implement intelligent chunking based on research
                        # Limit content to reasonable size for token budgeting
                        max_content_length = 1500  # Smaller chunks for better token management
                        if len(content) > max_content_length:
                            # Try to break at sentence boundaries
                            sentences = content.split('.')
                            truncated_content = ""
                            for sentence in sentences:
                                if len(truncated_content + sentence) < max_content_length:
                                    truncated_content += sentence + "."
                                else:
                                    break
                            content = truncated_content.strip() + "..."
                        else:
                            content = content.strip()
                        
                        # Add document structure context
                        enhanced_content = f"Document: {title}\nContent: {content}"
                        
                        all_chunks.append({
                            'content': enhanced_content,
                            'title': title,
                            'doc_id': doc_id,
                            'source': 'vector',
                            'similarity_score': chunk.metadata.get('score', 0.0),
                            'priority': chunk.metadata.get('priority_value', 2)
                        })
                except Exception as chunk_error:
                    log_message(f"Error processing vector chunk: {str(chunk_error)}", True)
                    continue
                    
            log_message(f"[VECTOR] Retrieved {len([c for c in all_chunks if c['source'] == 'vector'])} chunks from vector search after filtering")
    except Exception as e:
        log_message(f"Error in vector search: {str(e)}", True)
    
    # Get graph search results (contextual relationships) - WITH DOCUMENT FILTERING
    try:
        # Pass selected document IDs as filters to graph search
        filters = {"document_id": list(selected_doc_ids)} if selected_doc_ids else None
        graph_chunks = neo4j_manager.query_similar_text(query, limit=max_chunks, use_graph=True, filters=filters)
        log_message(f"[GRAPH] Raw graph chunks: {len(graph_chunks)}")
        
        for chunk in graph_chunks:
            try:
                title = chunk.metadata.get("title", "Unknown")
                doc_id = chunk.metadata.get("document_id", "unknown")
                content = chunk.page_content if hasattr(chunk, 'page_content') else str(chunk)
                
                # Apply document filtering - only include chunks from selected documents
                if selected_doc_ids and doc_id not in selected_doc_ids:
                    log_message(f"[FILTER] Skipping graph chunk from document {doc_id} (not in selected documents)")
                    continue
                
                # Enhanced content processing based on research
                if content and len(content.strip()) > 10:
                    # Implement intelligent chunking based on research
                    # Limit content to reasonable size for token budgeting
                    max_content_length = 1500  # Smaller chunks for better token management
                    if len(content) > max_content_length:
                        # Try to break at sentence boundaries
                        sentences = content.split('.')
                        truncated_content = ""
                        for sentence in sentences:
                            if len(truncated_content + sentence) < max_content_length:
                                truncated_content += sentence + "."
                            else:
                                break
                        content = truncated_content.strip() + "..."
                    else:
                        content = content.strip()
                    
                    # Add document structure context
                    enhanced_content = f"Document: {title}\nContent: {content}"
                    
                    all_chunks.append({
                        'content': enhanced_content,
                        'title': title,
                        'doc_id': doc_id,
                        'source': 'graph',
                        'similarity_score': chunk.metadata.get('score', 0.0),
                        'priority': chunk.metadata.get('priority_value', 2)
                    })
            except Exception as chunk_error:
                log_message(f"Error processing graph chunk: {str(chunk_error)}", True)
                continue
                
        log_message(f"[GRAPH] Retrieved {len([c for c in all_chunks if c['source'] == 'graph'])} chunks from graph search after filtering")
    except Exception as e:
        log_message(f"Error in graph search: {str(e)}", True)
    
    # Remove duplicates based on content similarity and filter out empty content
    unique_chunks = []
    seen_contents = set()
    
    for chunk in all_chunks:
        # Skip chunks with empty or very short content
        if not chunk.get('content') or len(chunk['content'].strip()) < 10:
            log_message(f"[RERANK] Skipping chunk with insufficient content: {chunk.get('title', 'Unknown')}")
            continue
            
        # Create a simplified content hash for deduplication
        content_hash = chunk['content'][:100].lower().replace(' ', '')
        if content_hash not in seen_contents:
            unique_chunks.append(chunk)
            seen_contents.add(content_hash)
    
    log_message(f"[RERANK] Deduplicated to {len(unique_chunks)} unique chunks with valid content")
    
    # Rerank chunks based on multiple factors
    def calculate_chunk_score(chunk):
        # Base score from similarity
        similarity_score = chunk.get('similarity_score', 0.0)
        
        # Priority boost (higher priority = higher score)
        priority_boost = chunk.get('priority', 2) * 0.1
        
        # Source preference (vector search often more precise)
        source_boost = 0.05 if chunk.get('source') == 'vector' else 0.0
        
        # Content length preference (not too short, not too long)
        content_length = len(chunk['content'])
        length_score = min(0.1, content_length / 1000) if content_length > 100 else -0.05
        
        # Query term density (how many query terms appear in chunk)
        query_terms = query.lower().split()
        content_lower = chunk['content'].lower()
        term_density = sum(1 for term in query_terms if term in content_lower) / len(query_terms)
        term_score = term_density * 0.2
        
        return similarity_score + priority_boost + source_boost + length_score + term_score
    
    # Sort by calculated score
    unique_chunks.sort(key=calculate_chunk_score, reverse=True)
    
    log_message(f"[RERANK] Top 5 chunk scores: {[calculate_chunk_score(chunk) for chunk in unique_chunks[:5]]}")
    
    return unique_chunks

def build_adaptive_context(chunks, query, max_tokens, model="gpt-4o-mini", reserve=None):
    """Build adaptive context based on token limits - UNIVERSAL PIPELINE"""
    if not chunks:
        log_message("[CONTEXT] No chunks provided for context building")
        return ""
    
    log_message(f"[CONTEXT] Building universal adaptive context for query: '{query}'")
    
    # Start with query context
    context_parts = []
    used_tokens = 0
    included_chunks = 0
    
    # Add query header
    query_header = f"Query: {query}\n\nRelevant information:\n"
    query_tokens = count_tokens(query_header, model)
    context_parts.append(query_header)
    used_tokens += query_tokens
    
    log_message(f"[CONTEXT] Query header: {query_tokens} tokens")
    
    # Calculate effective chunk budget (subtract reserve from input budget)
    if reserve is None:
        reserve = max(1000, int(0.05 * max_tokens))  # Default reserve: 5% of input budget or 1000 tokens
    
    chunk_budget = max_tokens - reserve
    log_message(f"[CONTEXT] Input budget: {max_tokens:,}, Reserve: {reserve:,}, Chunk budget: {chunk_budget:,}")
    
    # Process chunks with intelligent token management
    for i, chunk in enumerate(chunks):
        # Handle both dict format (from new reranking) and Document format (from old system)
        if isinstance(chunk, dict):
            # New format from get_best_chunks_with_reranking
            chunk_text = chunk['content']
            title = chunk['title']
        else:
            # Old Document format
            chunk_text = chunk.page_content if hasattr(chunk, 'page_content') else str(chunk)
            title = chunk.metadata.get("title", f"Document {i+1}") if hasattr(chunk, 'metadata') else f"Document {i+1}"
        
        chunk_tokens = count_tokens(chunk_text, model)
        
        log_message(f"[CONTEXT] Processing chunk '{title}' - Content length: {len(chunk_text)}, Tokens: {chunk_tokens}")
        
        if chunk_tokens == 0:
            log_message(f"[CONTEXT] Warning: Chunk '{title}' has 0 tokens, skipping")
            continue
            
        # Check if adding this chunk would exceed the chunk budget
        if used_tokens + chunk_tokens > chunk_budget:
            log_message(f"[CONTEXT] Chunk budget reached ({used_tokens}/{chunk_budget}), stopping chunk inclusion")
            break
            
        context_parts.append(chunk_text)
        used_tokens += chunk_tokens
        included_chunks += 1
        log_message(f"[CONTEXT] Included chunk from '{title}' ({chunk_tokens} tokens)")
    
    log_message(f"[CONTEXT] Universal pipeline: included {included_chunks} chunks, used {used_tokens:,}/{max_tokens:,} input tokens; reserve {reserve:,}")
    return "\n\n".join(context_parts)

def get_all_summaries(neo4j_manager, llm, selected_doc_ids=None):
    """Get summaries of selected documents for the current database pair"""
    try:
        # Use the current db_name for proper database pair isolation
        documents = neo4j_manager.get_document_list(neo4j_manager.db_name)
        summaries = {}
        
        for doc_id, title, chunks, priority in documents:
            # Filter by selected document IDs if provided
            if selected_doc_ids is not None and doc_id not in selected_doc_ids:
                continue
                
            # Get document content with proper db_name isolation
            with neo4j_manager.driver.session() as session:
                result = session.run("""
                MATCH (d:Document {document_id: $doc_id, db_name: $db_name})
                RETURN d.content AS content
                """, doc_id=doc_id, db_name=neo4j_manager.db_name)
                
                record = result.single()
                if record:
                    content = record["content"]
                    # Generate summary
                    summary = summarize_text(content, llm, max_tokens=200)
                    summaries[title] = summary
        
        log_message(f"[SUMMARIES] Generated summaries for {len(summaries)} selected documents")
        return summaries
    except Exception as e:
        log_message(f"Error getting summaries: {str(e)}", True)
        return {}

# Neo4j imports - will be conditionally imported
NEO4J_AVAILABLE = False
try:
    from neo4j import GraphDatabase
    import neo4j
    NEO4J_AVAILABLE = True
    log_message("Neo4j package successfully imported")
except ImportError:
    log_message("Warning: neo4j package not installed. Neo4j functionality will be disabled.", True)

# LangChain imports - will be conditionally imported
LANGCHAIN_AVAILABLE = False
try:
    # Import basic components from langchain
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    
    # Import directly from neo4j_vector module for compatibility with older versions
    from langchain_community.vectorstores.neo4j_vector import Neo4jVector
        
    LANGCHAIN_AVAILABLE = True
    log_message("LangChain packages successfully imported")
except ImportError:
    log_message("Warning: langchain packages not installed. RAG functionality will be disabled.", True)

# Embeddings imports - will be conditionally imported
EMBEDDINGS_AVAILABLE = False
try:
    from langchain_openai import AzureOpenAIEmbeddings
    EMBEDDINGS_AVAILABLE = True
    log_message("Embedding packages successfully imported")
except ImportError:
    log_message(
        "Warning: embedding packages not installed. Vector functionality will be limited.", True)


class Neo4jDatabaseManager:
    def __init__(self, uri="bolt://localhost:7687", username="neo4j", password="neo4j_password", database="neo4j", show_ui=True, db_name=None, model_key="azure"):
        self.uri = uri
        self.username = username
        self.password = password
        self.database = database
        self.show_ui = show_ui
        self.driver = None
        self.vector_store = None
        self.embeddings = None
        self.connected = False
        self.db_name = db_name
        self.model_key = model_key
        
        # Load config
        config_path = os.path.join(get_app_path(), "config.json")
        try:
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        except Exception as e:
            log_message(f"Error loading config: {str(e)}", True)
            self.config = {}
        
        # Create a file to store the password
        self.auth_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "neo4j_auth.json")
        self._load_or_create_auth()
        self.connect()
        # PATCH: Clean up any old Document nodes without db_name for strict isolation
        self.cleanup_old_documents_without_db_name()

    def _load_or_create_auth(self):
        """Load existing auth info or create new one"""
        try:
            if os.path.exists(self.auth_file):
                with open(self.auth_file, 'r') as f:
                    auth_data = json.load(f)
                    self.username = auth_data.get('username', self.username)
                    self.password = auth_data.get('password', self.password)
            else:
                self._save_auth()
        except Exception as e:
            log_message(f"Error loading auth info: {str(e)}", True)

    def _save_auth(self):
        """Save authentication information"""
        try:
            with open(self.auth_file, 'w') as f:
                json.dump({
                    'username': self.username,
                    'password': self.password
                }, f)
        except Exception as e:
            log_message(f"Error saving auth info: {str(e)}", True)

    def connect(self):
        """Connect to Neo4j database"""
        if not NEO4J_AVAILABLE:
            log_message("Neo4j functionality is not available", True)
            return False
            
        # Use a retry mechanism for connection
        max_retries = 5
        retry_delay = 2
        
        for attempt in range(max_retries):
            try:
                log_message(f"Connecting to Neo4j (attempt {attempt+1}/{max_retries})...")
                
                from neo4j import GraphDatabase, TrustAll, TRUST_ALL_CERTIFICATES
                
                # Try to connect with saved credentials first
                try:
                    self.driver = GraphDatabase.driver(
                        self.uri, 
                        auth=(self.username, self.password),
                        trusted_certificates=TrustAll(),
                        connection_timeout=15,
                        max_connection_lifetime=3600,
                        keep_alive=True
                    )
                    # Verify connectivity
                    self.driver.verify_connectivity()
                    self.connected = True
                    log_message("Successfully connected to Neo4j with saved credentials")
                    return True
                except Exception as e:
                    if "authentication failure" not in str(e).lower():
                        raise e
                    
                    # If saved credentials failed, try default ones
                    if self.driver:
                        self.driver.close()
                    
                    # Try with default credentials
                    self.driver = GraphDatabase.driver(
                        self.uri, 
                        auth=("neo4j", "neo4j"),
                        trusted_certificates=TrustAll(),
                        connection_timeout=15,
                        max_connection_lifetime=3600,
                        keep_alive=True
                    )
                    
                    # If we can connect with default password, change it
                    with self.driver.session(database=self.database) as session:
                        session.run(
                            "ALTER CURRENT USER SET PASSWORD FROM $old_pw TO $new_pw",
                            old_pw="neo4j",
                            new_pw=self.password
                        )
                    
                    # Close and reconnect with new password
                    self.driver.close()
                    
                    # Connect with the new password
                    self.driver = GraphDatabase.driver(
                        self.uri,
                        auth=(self.username, self.password),
                        trusted_certificates=TrustAll(),
                        connection_timeout=15,
                        max_connection_lifetime=3600,
                        keep_alive=True
                    )
                    
                    # Save the working credentials
                    self._save_auth()
                    
                    # Verify final connectivity
                    self.driver.verify_connectivity()
                    self.connected = True
                    log_message("Successfully connected to Neo4j and updated password")
                    return True
                    
            except Exception as e:
                log_message(f"Connection attempt {attempt+1} failed: {str(e)}", True)
                if self.driver:
                    try:
                        self.driver.close()
                    except:
                        pass
                    self.driver = None
                
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                else:
                    log_message("All connection attempts to Neo4j failed", True)
                    self.connected = False
                    return False
    
    def close(self):
        """Close the Neo4j connection"""
        try:
            if self.driver:
                self.driver.close()
                self.connected = False
                log_message("Neo4j connection closed")
        except Exception as e:
            log_message(f"Error closing Neo4j connection: {str(e)}", True)
    
    def ensure_database_exists(self):
        """Ensure the database exists, create it if it doesn't"""
        try:
            if not self.connected:
                log_message("Cannot ensure database exists - not connected", True)
                return False
            
            # First, connect to the system database to check/create our database
            with self.driver.session(database=self.database) as session:
                # Check if our database exists
                result = session.run("SHOW DATABASES YIELD name WHERE name = $db_name", db_name=self.database)
                exists = result.single() is not None
                
                if not exists:
                    log_message(f"Creating database: {self.database}")
                    # Create the database
                    session.run("CREATE DATABASE $db_name", db_name=self.database)
                    log_message(f"Database {self.database} created successfully")
                else:
                    log_message(f"Database {self.database} already exists")
            
            return True
        except Exception as e:
            log_message(f"Error ensuring database exists: {str(e)}", True)
            return False

    def initialize_vector_store(self, embeddings):
        """Initialize the vector store with Neo4j integration"""
        try:
            if not LANGCHAIN_AVAILABLE or not self.connected:
                log_message("LangChain or Neo4j connection not available", True)
                return False
            # For Neo4j 4.x compatibility, we'll use a more basic approach
            log_message("Initializing Neo4j vector store (Neo4j 4.x compatible mode)")
            with self.driver.session(database=self.database) as session:
                # Create constraints if they don't exist (Neo4j 4.x syntax)
                try:
                    session.run("""
                    CREATE CONSTRAINT FOR (d:Document) REQUIRE (d.document_id, d.db_name) IS UNIQUE
                    """)
                    log_message("Created document ID+db_name composite constraint")
                except Exception as e:
                    if "EquivalentSchemaRuleAlreadyExists" in str(e):
                        log_message("Document ID+db_name composite constraint already exists", True)
                    else:
                        log_message(f"Warning creating document constraint: {str(e)}", True)
                
                try:
                    session.run("""
                    CREATE CONSTRAINT FOR (c:Chunk) REQUIRE (c.chunk_id, c.db_name) IS UNIQUE
                    """)
                    log_message("Created chunk ID+db_name composite constraint")
                except Exception as e:
                    if "EquivalentSchemaRuleAlreadyExists" in str(e):
                        log_message("Chunk ID+db_name composite constraint already exists", True)
                    else:
                        log_message(f"Warning creating chunk constraint: {str(e)}", True)
                
                try:
                    session.run("""
                    CREATE CONSTRAINT FOR (e:__Entity__) REQUIRE (e.id, e.db_name) IS UNIQUE
                    """)
                    log_message("Created entity ID+db_name composite constraint")
                except Exception as e:
                    if "EquivalentSchemaRuleAlreadyExists" in str(e):
                        log_message("Entity ID+db_name composite constraint already exists", True)
                    else:
                        log_message(f"Warning creating entity constraint: {str(e)}", True)
                # Create full-text indexes for better search performance
                try:
                    session.run("""
                    CALL db.index.fulltext.createNodeIndex(
                        'entityFullTextIndex',
                        ['__Entity__'],
                        ['db_name', 'name', 'id', 'title']
                    )
                    """)
                    log_message("Created full-text index on __Entity__ (db_name, name, id, title)")
                except Exception as e:
                    if "An equivalent index already exists" in str(e):
                        log_message("Entity full-text index already exists", True)
                    else:
                        log_message(f"Error creating entity full-text index: {str(e)}", True)
                
                try:
                    session.run("""
                    CALL db.index.fulltext.createNodeIndex(
                        'documentFullTextIndex',
                        ['Document'],
                        ['db_name', 'title', 'content']
                    )
                    """)
                    log_message("Created full-text index on Document (db_name, title, content)")
                except Exception as e:
                    if "An equivalent index already exists" in str(e):
                        log_message("Document full-text index already exists", True)
                    else:
                        log_message(f"Error creating document full-text index: {str(e)}", True)
                
                try:
                    session.run("""
                    CALL db.index.fulltext.createNodeIndex(
                        'chunkFullTextIndex',
                        ['Chunk'],
                        ['db_name', 'content', 'title']
                    )
                    """)
                    log_message("Created full-text index on Chunk (db_name, content, title)")
                except Exception as e:
                    if "An equivalent index already exists" in str(e):
                        log_message("Chunk full-text index already exists", True)
                    else:
                        log_message(f"Error creating chunk full-text index: {str(e)}", True)
                # Create a simple node to ensure we have at least one node in the graph
                try:
                    session.run("""
                    MERGE (d:Document {document_id: 'placeholder', db_name: $db_name, content: 'Initial placeholder document'})
                    """, db_name=self.db_name)
                    log_message("Created placeholder document node")
                except Exception as e:
                    log_message(f"Warning creating placeholder: {str(e)}", True)
            # Create our custom Neo4j vector store implementation compatible with Neo4j 4.x
            from langchain_core.documents import Document
            from langchain_core.vectorstores import VectorStore
            
            class Neo4jVectorStore4x(VectorStore):
                """Custom Neo4j Vector Store for Neo4j 4.x compatibility"""
                
                def __init__(self, driver, embedding_function, database="neo4j", db_name=None):
                    self.driver = driver
                    self.embedding_function = embedding_function
                    self.database = database
                    self.db_name = db_name
                
                def _generate_chunk_id(self, document_id, content, chunk_idx=None):
                    """Generate a stable chunk ID based on document ID and content hash"""
                    import hashlib
                    content_hash = hashlib.md5(content.encode('utf-8')).hexdigest()
                    if chunk_idx is not None:
                        return f"{document_id}_{chunk_idx}_{content_hash}"
                    return f"{document_id}_{content_hash}"
                
                def add_documents(self, documents):
                    """Add documents to the vector store with batch processing for better performance"""
                    try:
                        # Process documents in batches to improve performance
                        batch_size = 20  # Process more documents per batch for better throughput
                        
                        # Initialize a dictionary to track nodes by the last character of their ID
                        # This helps distribute documents to minimize lock contention
                        partition_buckets = {}
                        
                        # Assign documents to partitions based on document_id hash
                        for doc in documents:
                            doc_id = doc.metadata.get("document_id", "unknown")
                            # Simple partitioning by last character of the ID hash
                            partition_key = hash(doc_id) % 10
                            if partition_key not in partition_buckets:
                                partition_buckets[partition_key] = []
                            partition_buckets[partition_key].append(doc)
                        
                        # Process each partition bucket sequentially to avoid lock conflicts
                        for partition_key, partition_docs in partition_buckets.items():
                            log_message(f"Processing partition {partition_key} with {len(partition_docs)} documents")
                            
                            # Process in batches within each partition
                            for i in range(0, len(partition_docs), batch_size):
                                batch = partition_docs[i:i+batch_size]
                                
                                # Create all embeddings for the batch
                                embeddings_batch = []
                                metadata_batch = []
                                contents_batch = []
                                
                                # First collect all content to be embedded
                                for doc in batch:
                                    content = doc.page_content
                                    contents_batch.append(content)
                                    
                                    # Extract metadata
                                    metadata = {
                                        "document_id": doc.metadata.get("document_id", "unknown"),
                                        "title": doc.metadata.get("title", "Untitled"),
                                        "content": content,
                                        "raw_metadata": {k: v for k, v in doc.metadata.items() 
                                                       if isinstance(v, (str, int, float, bool))}
                                    }
                                    metadata_batch.append(metadata)
                                
                                # Now create embeddings more efficiently as a batch if supported
                                try:
                                    # Try to generate embeddings in one batch if the embedding function supports it
                                    if hasattr(self.embedding_function, "embed_documents"):
                                        embeddings_batch = self.embedding_function.embed_documents(contents_batch)
                                    else:
                                        # Fall back to individual embedding generation
                                        for content in contents_batch:
                                            try:
                                                embedding = self.embedding_function.embed_query(content)
                                                embeddings_batch.append(embedding)
                                            except Exception as e:
                                                log_message(f"Error generating embedding: {str(e)}", True)
                                                # Add None to keep indexes aligned
                                                embeddings_batch.append(None)
                                except Exception as e:
                                    log_message(f"Error in batch embedding: {str(e)}", True)
                                    # Fall back to individual embedding generation
                                    for content in contents_batch:
                                        try:
                                            embedding = self.embedding_function.embed_query(content)
                                            embeddings_batch.append(embedding)
                                        except Exception as e:
                                            log_message(f"Error generating embedding: {str(e)}", True)
                                            # Add None to keep indexes aligned
                                            embeddings_batch.append(None)
                                
                                # Now process the batch in one session
                                if embeddings_batch:
                                    with self.driver.session(database=self.database) as session:
                                        # Create a transaction function to process the entire batch
                                        def create_documents_tx(tx):
                                            successful = 0
                                            for idx, metadata in enumerate(metadata_batch):
                                                # Skip entries with failed embeddings
                                                if idx >= len(embeddings_batch) or embeddings_batch[idx] is None:
                                                    continue
                                                
                                                try:
                                                    # Create content-hash-based chunk ID for stability
                                                    chunk_id = self._generate_chunk_id(metadata["document_id"], metadata["content"], idx)
                                                    
                                                    tx.run("""
                                                    MERGE (c:Chunk {chunk_id: $chunk_id, db_name: $db_name})
                                                    SET c.content = $content,
                                                        c.title = $title,
                                                        c.document_id = $document_id,
                                                        c.embedding = $embedding,
                                                        c.updated_at = datetime()
                                                    WITH c
                                                    MERGE (d:Document {document_id: $document_id, db_name: $db_name})
                                                    MERGE (c)-[:PART_OF]->(d)
                                                    """, 
                                                    chunk_id=chunk_id,
                                                    db_name=self.db_name,
                                                    content=metadata["content"], 
                                                    title=metadata["title"],
                                                    document_id=metadata["document_id"],
                                                    embedding=embeddings_batch[idx])
                                                    
                                                    # Add metadata as properties in a single query
                                                    if metadata["raw_metadata"]:
                                                        # Build SET clauses dynamically
                                                        set_clauses = []
                                                        params = {"doc_id": metadata["document_id"], "db_name": self.db_name}
                                                        
                                                        for meta_key, meta_value in metadata["raw_metadata"].items():
                                                            param_name = f"meta_{meta_key}_{idx}"
                                                            set_clauses.append(f"d.meta_{meta_key} = ${param_name}")
                                                            params[param_name] = meta_value
                                                        
                                                        if set_clauses:
                                                            meta_query = f"""
                                                            MATCH (d:Document {{document_id: $doc_id, db_name: $db_name}})
                                                            SET {', '.join(set_clauses)}
                                                            """
                                                            tx.run(meta_query, **params)
                                                    successful += 1
                                                except Exception as e:
                                                    log_message(f"Error processing document {metadata['document_id']}: {str(e)}", True)
                                            return successful
                                        
                                        # Execute the batch transaction
                                        try:
                                            successful = session.execute_write(create_documents_tx)
                                            log_message(f"Added batch of {successful} documents to vector store")
                                        except Exception as e:
                                            # Use write_transaction for older Neo4j versions
                                            log_message(f"Falling back to write_transaction: {str(e)}", True)
                                            successful = session.write_transaction(create_documents_tx)
                                            log_message(f"Added batch of {successful} documents to vector store")
                    
                    except Exception as e:
                        log_message(f"Error in batch document processing: {str(e)}", True)
                        return False
                
                def similarity_search(self, query, k=1000, filter_dict=None):
                    """Search for similar documents with optional filtering"""
                    # Get embedding for the query
                    try:
                        query_embedding = self.embedding_function.embed_query(query)
                    except Exception as e:
                        log_message(f"Error generating query embedding: {str(e)}", True)
                        return []
                    
                    # Build filter clause for document filtering
                    filter_clause = ""
                    params = {"query_embedding": query_embedding, "k": k, "db_name": self.db_name}
                    
                    if filter_dict and "document_id" in filter_dict:
                        doc_ids = filter_dict["document_id"]
                        if doc_ids:
                            filter_clause = "AND c.document_id IN $doc_ids"
                            params["doc_ids"] = doc_ids
                            log_message(f"[VECTOR STORE] Filtering by document IDs: {doc_ids}")
                    
                    # FIXED: Query Chunk embeddings instead of Document embeddings
                    with self.driver.session(database=self.database) as session:
                        cypher_query = f"""
                        MATCH (c:Chunk {{db_name: $db_name}})
                        WHERE c.embedding IS NOT NULL {filter_clause}
                        WITH c, 
                             REDUCE(dot = 0.0, i IN RANGE(0, SIZE(c.embedding) - 1) | 
                                dot + c.embedding[i] * $query_embedding[i]) /
                             (SQRT(REDUCE(norm = 0.0, i IN RANGE(0, SIZE(c.embedding) - 1) | 
                                norm + c.embedding[i] * c.embedding[i])) *
                              SQRT(REDUCE(norm = 0.0, i IN RANGE(0, SIZE($query_embedding) - 1) | 
                                norm + $query_embedding[i] * $query_embedding[i]))) AS score
                        ORDER BY score DESC 
                        LIMIT $k
                        RETURN c.content AS content, c.title AS title, c.document_id AS document_id, c.chunk_id AS chunk_id, score
                        """
                        
                        result = session.run(cypher_query, **params)
                        
                        # Convert results to Document objects
                        documents = []
                        for record in result:
                            # Create metadata from fields
                            metadata = {
                                "document_id": record["document_id"],
                                "title": record["title"],
                                "chunk_id": record["chunk_id"],
                                "score": record["score"],
                                "priority": "Medium"  # Default priority, will be updated later if available
                            }
                            
                            # Create Document object
                            doc = Document(
                                page_content=record["content"],
                                metadata=metadata
                            )
                            documents.append(doc)
                        
                        return documents
                
                def add_texts(self, texts, metadatas=None, **kwargs):
                    """Add texts to the vector store"""
                    if metadatas is None:
                        metadatas = [{} for _ in texts]
                    
                    # Convert to Document objects
                    documents = []
                    for i, text in enumerate(texts):
                        metadata = metadatas[i] if i < len(metadatas) else {}
                        doc = Document(page_content=text, metadata=metadata)
                        documents.append(doc)
                    
                    # Add documents
                    self.add_documents(documents)
                    
                    # Return empty list of IDs (not used in this implementation)
                    return []
                    
                def as_retriever(self, **kwargs):
                    """Return a retriever interface for the vector store"""
                    from langchain.retrievers import VectorStoreRetriever
                    return VectorStoreRetriever(vectorstore=self, **kwargs)
                
                @classmethod
                def from_texts(cls, texts, embedding, metadatas=None, db_name=None, **kwargs):
                    """Create a Neo4jVectorStore4x from a list of texts."""
                    # Process driver from kwargs
                    driver = kwargs.get("driver", None)
                    if driver is None:
                        url = kwargs.get("url")
                        username = kwargs.get("username", "")
                        password = kwargs.get("password", "")
                        database = kwargs.get("database", "neo4j")
                        
                        # Import here to avoid circular imports
                        from neo4j import GraphDatabase, TrustAll
                        
                        driver = GraphDatabase.driver(
                            url, 
                            auth=(username, password),
                            trusted_certificates=TrustAll()
                        )
                    
                    # Create Neo4jVectorStore instance
                    vs = cls(
                        driver=driver,
                        embedding_function=embedding,
                        database=kwargs.get("database", "neo4j"),
                        db_name=db_name
                    )
                    
                    # Add texts if provided
                    if texts:
                        vs.add_texts(texts=texts, metadatas=metadatas)
                    
                    return vs
            
            # Initialize the vector store with our embedding function and db_name
            self.vector_store = Neo4jVectorStore4x(
                driver=self.driver,
                embedding_function=embeddings,
                database=self.database,
                db_name=self.db_name
            )
            
            log_message("Vector store initialized successfully (Neo4j 4.x compatibility mode)")
            return True
        except Exception as e:
            log_message(f"Error initializing vector store: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return False

    def add_document(self, document_id, title, content, metadata=None):
        """Add a document to both Neo4j graph database and vector store with optimized batch processing"""
        try:
            if not self.connected:
                log_message("Not connected to Neo4j", True)
                return False
            # Use the logical db_name for isolation
            logical_db_name = self.db_name if self.db_name else self.database
            # Create safe metadata - ensure it contains only primitive types
            safe_metadata = {}
            if metadata:
                for k, v in metadata.items():
                    # Skip nested objects and complex types
                    if isinstance(v, (str, int, float, bool)) or (isinstance(v, list) and all(isinstance(i, (str, int, float, bool)) for i in v)):
                        safe_metadata[k] = v
                    else:
                        # Convert complex objects to string representation
                        safe_metadata[k] = str(v)
            # STEP 1: Add to Neo4j graph database with a single transaction
            with self.driver.session(database=self.database) as session:
                def create_document_tx(tx):
                    # Create the document node with all metadata in one operation
                    metadata_props = {f"meta_{k}": v for k, v in safe_metadata.items()}
                    all_props = {
                        "document_id": document_id,
                        "title": title,
                        "content": content,
                        "priority": safe_metadata.get("priority", "Medium"),
                        "db_name": logical_db_name,
                        **metadata_props
                    }
                    # Use a plain string for the Cypher query and SET d += $all_props
                    query = '''
                    MERGE (d:Document {document_id: $document_id, db_name: $db_name})
                    SET d += $all_props,
                        d.updated_at = datetime()
                    '''
                    tx.run(query, document_id=document_id, db_name=logical_db_name, all_props=all_props)
                    log_message(f"Created document node with {len(metadata_props)} metadata properties")
                    return True
                # Execute the transaction
                session.write_transaction(create_document_tx)
            
            # STEP 2: Add to vector store if available - this uses the optimized batch processing already
            vector_store_success = False
            if LANGCHAIN_AVAILABLE and self.vector_store:
                try:
                    from langchain_core.documents import Document
                    from langchain.text_splitter import RecursiveCharacterTextSplitter
                    
                    # Create metadata for langchain document
                    lc_metadata = safe_metadata.copy()
                    lc_metadata["document_id"] = document_id
                    lc_metadata["title"] = title
                    
                    # Handle XLSX batches differently - no chunking to preserve batch integrity
                    if safe_metadata.get("is_xlsx_batch", False):
                        # For XLSX batches, treat the entire batch as one chunk
                        docs = [Document(page_content=content, metadata=lc_metadata)]
                        log_message(f"XLSX batch (rows {safe_metadata.get('row_start', 'unknown')}-{safe_metadata.get('row_end', 'unknown')}) processed as single chunk")
                    else:
                        # Use more aggressive chunking for better vector embedding performance
                        text_splitter = RecursiveCharacterTextSplitter(
                            chunk_size=800,  # Larger chunks for better Neo4j performance
                            chunk_overlap=50  # Minimal overlap to reduce redundancy
                        )
                        
                        # Split document into chunks
                        docs = text_splitter.create_documents(
                            texts=[content],
                            metadatas=[lc_metadata]
                        )
                    
                    # Add to vector store - this now uses batching internally with our optimized method
                    start_time = time.time()
                    self.vector_store.add_documents(docs)
                    duration = time.time() - start_time
                    log_message(f"Added document {document_id} to vector store with {len(docs)} chunks in {duration:.2f} seconds")
                    vector_store_success = True
                except Exception as e:
                    log_message(f"Error adding document to vector store: {str(e)}", True)
                    # Continue even if vector store addition fails - we still have the graph data
            
            # STEP 2.5: Chunk nodes are now created by the vector store with embeddings
            # No need to create them separately here
            
            # STEP 3: Add to knowledge graph (optimized version)
            start_time = time.time()
            try:
                graph_success = self.add_document_to_knowledge_graph(document_id, title, content, safe_metadata)
                duration = time.time() - start_time
                log_message(f"Knowledge graph processing completed in {duration:.2f} seconds")
                # PATCH: Neo4j 4.x workaround: wait for full-text index to update
                
                log_message("Waiting for full-text index to update (Neo4j 4.x workaround)...")
                time.sleep(3)
                log_message("Waited 3 seconds for full-text index update")
            except Exception as e:
                log_message(f"Error in knowledge graph processing: {str(e)}", True)
                graph_success = False
            
            # Return true if either component succeeded
            if vector_store_success or graph_success:
                log_message(f"Added document {document_id} to database")
                return True
            else:
                log_message(f"Failed to add document {document_id} to either vector store or knowledge graph", True)
                return False
        except Exception as e:
            log_message(f"Error adding document to database: {str(e)}", True)
            return False
    
    def remove_document(self, document_id, db_name=None):
        """Remove a document from both the Neo4j database and vector store for the given db_name"""
        try:
            if not self.connected:
                log_message("Neo4j connection not available", True)
                return False
            db_name = db_name or self.db_name or self.database
            
            # Check if this is a base document that might have XLSX row documents
            base_doc_exists = False
            with self.driver.session(database=self.database) as session:
                result = session.run(
                    "MATCH (d:Document {document_id: $id, db_name: $db_name}) RETURN count(d) AS count",
                    id=document_id,
                    db_name=db_name
                )
                base_doc_exists = result.single()["count"] > 0
            
            # Check if there are any XLSX batch documents for this base document
            xlsx_batch_docs_exist = False
            with self.driver.session(database=self.database) as session:
                result = session.run(
                    "MATCH (d:Document {db_name: $db_name}) WHERE d.document_id STARTS WITH $base_id + '_batch_' RETURN count(d) AS count",
                    base_id=document_id,
                    db_name=db_name
                )
                xlsx_batch_docs_exist = result.single()["count"] > 0
            
            if not base_doc_exists and not xlsx_batch_docs_exist:
                log_message(f"Document {document_id} and its XLSX batches not found in database for db_name {db_name}")
                return False
            
            # STEP 1: Remove from Neo4j database
            with self.driver.session(database=self.database) as session:
                # Delete the base document and all its XLSX batch documents, along with their chunks
                session.run(
                    """
                    MATCH (d:Document {db_name: $db_name})
                    WHERE d.document_id = $id OR d.document_id STARTS WITH $base_id + '_batch_'
                    OPTIONAL MATCH (c:Chunk {db_name: $db_name})
                    WHERE c.document_id = $id OR c.document_id STARTS WITH $base_id + '_batch_'
                    DETACH DELETE d, c
                    """,
                    id=document_id,
                    base_id=document_id,
                    db_name=db_name
                )
                
                # STEP 1.5: Clean up orphaned entities
                session.run(
                    """
                    MATCH (e:__Entity__ {db_name: $db_name})
                    WHERE NOT EXISTS((e)-[:CONTAINS]-(:Document {db_name: $db_name}))
                    AND NOT EXISTS((e)-[:CONTAINS]-(:Chunk {db_name: $db_name}))
                    DETACH DELETE e
                    """,
                    db_name=db_name
                )
            
            deleted_count = 0
            if base_doc_exists:
                deleted_count += 1
            if xlsx_batch_docs_exist:
                with self.driver.session(database=self.database) as session:
                    result = session.run(
                        "MATCH (d:Document {db_name: $db_name}) WHERE d.document_id STARTS WITH $base_id + '_batch_' RETURN count(d) AS count",
                        base_id=document_id,
                        db_name=db_name
                    )
                    deleted_count += result.single()["count"]
            
            log_message(f"Document {document_id} and {deleted_count - 1} XLSX batch documents removed from database for db_name {db_name}")
            return True
        except Exception as e:
            log_message(f"Error removing document from database: {str(e)}", True)
            return False
    
    def delete_all_documents(self, db_name=None):
        """Delete all documents from both Neo4j and vector databases for the given db_name while preserving the databases themselves"""
        try:
            if not self.connected:
                log_message("Neo4j connection not available", True)
                return False
            db_name = db_name or self.db_name or self.database
            # STEP 1: Delete all documents from Neo4j database
            with self.driver.session(database=self.database) as session:
                # Delete all document nodes, chunk nodes, and their relationships for the current db_name
                # Exclude the placeholder document
                session.run("""
                    MATCH (d:Document {db_name: $db_name})
                    WHERE d.document_id <> 'placeholder'
                    OPTIONAL MATCH (c:Chunk {db_name: $db_name})
                    DETACH DELETE d, c
                """, db_name=db_name)
                
                # Clean up orphaned entities
                session.run("""
                    MATCH (e:__Entity__ {db_name: $db_name})
                    WHERE NOT EXISTS((e)-[:CONTAINS]-(:Document {db_name: $db_name}))
                    AND NOT EXISTS((e)-[:CONTAINS]-(:Chunk {db_name: $db_name}))
                    DETACH DELETE e
                """, db_name=db_name)
                
                log_message(f"Deleted all documents and orphaned entities from Neo4j database for db_name {db_name}")
            # STEP 2: Reinitialize vector store to clear it (if needed)
            if LANGCHAIN_AVAILABLE and self.vector_store:
                try:
                    current_embedding_function = self.vector_store.embedding_function
                    success = self.initialize_vector_store(current_embedding_function)
                    if success:
                        log_message("Vector store reinitialized and cleared")
                    else:
                        log_message("Failed to reinitialize vector store", True)
                except Exception as e:
                    log_message(f"Error reinitializing vector store: {str(e)}", True)
            log_message("All documents deleted successfully for db_name {db_name}")
            return True
        except Exception as e:
            log_message(f"Error deleting all documents: {str(e)}", True)
            return False
    
    def get_document_list(self, db_name=None):
        """Get list of documents in the database for the given db_name (database pair)"""
        try:
            db_name = db_name or self.db_name or self.database
            with self.driver.session(database=self.database) as session:
                result = session.run("""
                    MATCH (d:Document {db_name: $db_name})
                    WHERE d.title IS NOT NULL AND d.title <> 'None' AND d.document_id <> 'placeholder'
                    OPTIONAL MATCH (c:Chunk {db_name: $db_name})-[:PART_OF]->(d)
                    RETURN d.document_id as id, d.title as title, COUNT(c) as chunks, 
                           d.priority as priority
                    ORDER BY d.title
                """, db_name=db_name)
                return [(record["id"], record["title"], record["chunks"], 
                         record["priority"] if record["priority"] is not None else "Medium") 
                        for record in result]
        except Exception as e:
            log_message(f"Error getting document list: {str(e)}", True)
            return []
    
    def query_similar_text(self, query, limit=1000, use_graph=False, filters=None):
        """
        Query for similar text chunks using vector store or graph relationships,
        with advanced metadata filtering and strict db_name isolation.
        """
        try:
            if not self.connected:
                log_message("Neo4j connection not available", True)
                return []
            # Use the logical db_name for isolation (not the physical database name)
            logical_db_name = self.db_name if self.db_name else self.database
            # Build dynamic filter clause for Cypher
            filter_clauses = []
            params = {"query": query.lower(), "limit": limit, "db_name": logical_db_name}
            if filters:
                for key, value in filters.items():
                    if key == "document_id":
                        # Handle document_id specially for IN clause
                        continue  # We'll handle this separately in the graph search
                    filter_clauses.append(f"d.{key} = ${{key}}")
                    params[key] = value
            filter_str = " AND ".join(filter_clauses)
            if filter_str:
                filter_str = " AND " + filter_str
            # METHOD 1: Vector search (unchanged)
            if not use_graph and self.vector_store:
                try:
                    results = self.vector_store.similarity_search(query=query, k=limit)
                    log_message(f"Found {len(results)} similar documents using vector search")
                    # Priority sorting as before
                    if hasattr(wx.GetApp(), 'document_priorities'):
                        app = wx.GetApp()
                        priority_values = {"High": 3, "Medium": 2, "Low": 1}
                        for doc in results:
                            priority = doc.metadata.get("priority", app.document_priorities.get(doc.metadata.get("title", ""), "Medium"))
                            priority_value = priority_values.get(priority, 2)
                            doc.metadata["priority_value"] = priority_value
                            doc.metadata["priority"] = priority
                        results = sorted(results, key=lambda doc: (doc.metadata.get("priority_value", 2), doc.metadata.get("score", 0.0)), reverse=True)
                    return results
                except Exception as e:
                    log_message(f"Error querying vector store: {str(e)}", True)
            # METHOD 2: Graph search (WITH document filtering)
            with self.driver.session(database=self.database) as session:
                if use_graph:
                    try:
                        # Build document filter clause and parameters
                        doc_filter_clause = ""
                        if filters and "document_id" in filters:
                            doc_ids = filters["document_id"]
                            if doc_ids:
                                # Create IN clause for document filtering with proper parameter binding
                                doc_filter_clause = "AND d.document_id IN $doc_ids"
                                params["doc_ids"] = doc_ids
                                log_message(f"[GRAPH FILTER] Filtering by document IDs: {doc_ids}")
                        
                        # Enhanced graph search with relevance scoring and document filtering (FIXED: Allow multiple chunks per document)
                        cypher = (
                            "MATCH (d:Document {db_name: $db_name})\n"
                            f"WHERE d.document_id <> 'placeholder' {doc_filter_clause}\n"
                            "WITH d, \n"
                            "     CASE \n"
                            "        WHEN toLower(d.content) CONTAINS toLower($query) THEN 2.0\n"
                            "        ELSE 1.0 \n"
                            "     END AS relevance_score\n"
                            "MATCH (c:Chunk {db_name: $db_name})-[:PART_OF]->(d)\n"
                            "OPTIONAL MATCH (c)-[:CONTAINS]->(e:__Entity__ {db_name: $db_name})\n"
                            "WITH d, c, collect(DISTINCT coalesce(e.name, e.id, e.title)) AS related_entities, size((c)--()) AS degree, relevance_score\n"
                            "ORDER BY relevance_score DESC, degree DESC, d.priority DESC\n"
                            "LIMIT $limit\n"
                            "RETURN d, c, related_entities, degree, relevance_score\n"
                        )
                        log_message("Running graph search Cypher query (multiple chunks per document, Neo4j 4.x, no APOC):")
                        log_message(f"Cypher: {cypher}")
                        log_message(f"Params: {params}")
                        result = session.run(cypher, params)
                        raw_records = list(result)
                        log_message(f"Raw records returned: {len(raw_records)}")
                        for i, record in enumerate(raw_records):
                            log_message(f"Record {i}: {record}")
                        # Process results with metadata enrichment for chunk and document
                        try:
                            from langchain_core.documents import Document
                        except ImportError:
                            log_message("langchain_core.documents not available, using custom Document class", True)
                            class Document:
                                def __init__(self, page_content, metadata=None):
                                    self.page_content = page_content
                                    self.metadata = metadata or {}
                        documents = []
                        for record in raw_records:
                            d = record["d"]
                            c = record["c"]
                            metadata = dict(d)
                            metadata.update({k: v for k, v in c.items() if k not in metadata})
                            metadata["related_entities"] = record.get("related_entities", [])
                            metadata["score"] = record["degree"]
                            metadata["relevance_score"] = record.get("relevance_score", 1.0)
                            metadata["source"] = "graph_search"
                            log_message(f"[GRAPH SEARCH RESULT] Title: {metadata.get('title')}, Document ID: {metadata.get('document_id')}, Chunk ID: {c.get('chunk_id')}, db_name: {metadata.get('db_name')}")
                            doc = Document(
                                page_content=c.get("content", ""),
                                metadata=metadata
                            )
                            documents.append(doc)
                        # Priority sorting as before
                        if hasattr(wx.GetApp(), 'document_priorities'):
                            app = wx.GetApp()
                            priority_values = {"High": 3, "Medium": 2, "Low": 1}
                            for doc in documents:
                                priority = doc.metadata.get("priority", app.document_priorities.get(doc.metadata.get("title", ""), "Medium"))
                                priority_value = priority_values.get(priority, 2)
                                doc.metadata["priority_value"] = priority_value
                                doc.metadata["priority"] = priority
                            documents = sorted(documents, key=lambda doc: (doc.metadata.get("priority_value", 2), doc.metadata.get("score", 0.0)), reverse=True)
                        log_message(f"Found {len(documents)} similar documents using graph search (multiple chunks per document, Neo4j 4.x, no APOC)")
                        return documents
                    except Exception as e:
                        log_message(f"Error in graph document retrieval: {str(e)}", True)
                        return []
                else:
                    # Enhanced text search with relevance scoring and match counting
                    result = session.run("""
                    MATCH (d:Document {db_name: $db_name})
                    WHERE d.document_id <> 'placeholder' AND toLower(d.content) CONTAINS toLower($search_query)
                    WITH d, 
                         LENGTH(SPLIT(toLower(d.content), toLower($search_query))) - 1 AS match_count,
                         CASE 
                            WHEN toLower(d.content) CONTAINS toLower($search_query) THEN 2.0
                            ELSE 1.0 
                         END AS relevance_score
                    ORDER BY match_count DESC, relevance_score DESC, d.priority DESC
                    LIMIT $max_limit
                    RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, match_count AS score
                    """, {"search_query": query, "max_limit": limit, "db_name": logical_db_name})
                    try:
                        from langchain_core.documents import Document
                    except ImportError:
                        log_message("langchain_core.documents not available, using custom Document class", True)
                        class Document:
                            def __init__(self, page_content, metadata=None):
                                self.page_content = page_content
                                self.metadata = metadata or {}
                    documents = []
                    for record in result:
                        metadata = {
                            "document_id": record["document_id"],
                            "title": record["title"],
                            "score": record["score"],
                            "priority": record["priority"] if record["priority"] is not None else "Medium",
                            "source": "text_search"
                        }
                        doc = Document(
                            page_content=record["content"],
                            metadata=metadata
                        )
                        documents.append(doc)
                    # Priority sorting as before
                    if hasattr(wx.GetApp(), 'document_priorities'):
                        app = wx.GetApp()
                        priority_values = {"High": 3, "Medium": 2, "Low": 1}
                        for doc in documents:
                            priority = doc.metadata.get("priority", app.document_priorities.get(doc.metadata.get("title", ""), "Medium"))
                            priority_value = priority_values.get(priority, 2)
                            doc.metadata["priority_value"] = priority_value
                            doc.metadata["priority"] = priority
                        documents = sorted(documents, key=lambda doc: (doc.metadata.get("priority_value", 2), doc.metadata.get("score", 0.0)), reverse=True)
                    log_message(f"Found {len(documents)} documents using text search (fallback)")
                    return documents
        except Exception as e:
            log_message(f"Error querying similar text: {str(e)}", True)
            return []
    
    def create_document_relationship(self, source_id, target_id, relationship_type, properties=None):
        """Create a relationship between two documents"""
        try:
            if not self.connected:
                log_message("Neo4j connection not available", True)
                return False
                
            if properties is None:
                properties = {}
                
            # Create relationship
            with self.driver.session(database=self.database) as session:
                # Sanitize relationship type for use as Neo4j relationship type
                sanitized_rel_type = self._sanitize_relationship_type(relationship_type)
                
                result = session.run(
                    f"""
                    MATCH (source:Document {{document_id: $source_id, db_name: $db_name}})
                    MATCH (target:Document {{document_id: $target_id, db_name: $db_name}})
                    WITH source, target
                    MERGE (source)-[r:{sanitized_rel_type}]->(target)
                    SET r.type = $rel_type,
                        r += $properties,
                        r.updated_at = datetime()
                    RETURN count(r) AS count
                    """,
                    source_id=source_id,
                    target_id=target_id,
                    rel_type=relationship_type,
                    properties=properties,
                    db_name=self.db_name
                )
                
                created = result.single()["count"] > 0
                
            if created:
                log_message(f"Created {relationship_type} relationship between {source_id} and {target_id}")
                return True
            else:
                log_message(f"Failed to create relationship between {source_id} and {target_id}", True)
                return False
        except Exception as e:
            log_message(f"Error creating document relationship: {str(e)}", True)
            return False

    def add_document_to_knowledge_graph(self, document_id, title, content, metadata=None):
        """Add a document to the knowledge graph by extracting entities and relationships"""
        try:
            if not self.connected:
                log_message("Not connected to Neo4j", True)
                return False
            
            # Initialize logging for KG ingestion
            log_message(f"[KG INGESTION] Starting knowledge graph ingestion for document_id: {document_id}, db_name: {self.db_name}")
            
            # Track entities and relationships for logging
            total_entities_extracted = 0
            total_entities_written = 0
            total_relationships_extracted = 0
            total_relationships_written = 0
            extracted_entities = []
            extracted_relationships = []
                
            # Import required libraries
            required_libs = [
                "langchain_core.documents",
                "langchain.text_splitter",
                "langchain_experimental.graph_transformers",
                "langchain_openai"
            ]
            
            missing_libs = []
            imported_modules = {}
            
            # Check each required library
            for lib in required_libs:
                try:
                    module_name = lib.split(".")[-1]
                    imported_modules[module_name] = importlib.import_module(lib)
                except ImportError as e:
                    missing_libs.append(f"{lib}: {str(e)}")
            
            if missing_libs:
                log_message(f"[KG INGESTION] [ERROR] Required libraries for knowledge graph are missing: {', '.join(missing_libs)}", True)
                log_message(f"[KG INGESTION] [WARNING] Knowledge graph features will be limited for document {document_id}. Document will still be available for vector search.", True)
                # We'll still create the base document node so it can be found by vector search
                with self.driver.session(database=self.database) as session:
                    session.run("""
                    MERGE (d:Document {document_id: $doc_id, db_name: $db_name})
                    SET d.title = $title,
                        d.content = $content,
                        d.updated_at = datetime()
                    """, doc_id=document_id, title=title, content=content, db_name=self.db_name)
                    log_message(f"[KG INGESTION] [WARNING] Created placeholder document node for {document_id} - missing required libraries")
                return False
                
            # We have all required libs - extract the imported modules
            Document = imported_modules.get("documents").Document
            RecursiveCharacterTextSplitter = imported_modules.get("text_splitter").RecursiveCharacterTextSplitter
            LLMGraphTransformer = imported_modules.get("graph_transformers").LLMGraphTransformer
            ChatOpenAI = imported_modules.get("langchain_openai").ChatOpenAI
            
            # Use LLM to extract entities and relationships
            # First, split document into manageable chunks
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=100
            )
            
            # Create LangChain document with metadata
            lc_metadata = {}
            if metadata:
                lc_metadata = {k: v for k, v in metadata.items() if isinstance(v, (str, int, float, bool))}
            lc_metadata["document_id"] = document_id
            lc_metadata["title"] = title
            
            # Create document chunks
            doc = Document(page_content=content, metadata=lc_metadata)
            chunks = text_splitter.split_documents([doc])
            
            # Initialize LLM and graph transformer
            llm = None
            try:
                # Get model configuration
                model_config = self.config.get("models", {}).get(self.model_key)
                if not model_config:
                    log_message(f"{self.model_key} model configuration not found", True)
                    raise ValueError(f"{self.model_key} model configuration not found")
                
                # Get API key from environment
                api_key = os.environ.get(model_config.get("api_key_env"))
                if not api_key:
                    log_message(f"API key not found for {self.model_key}", True)
                    raise ValueError(f"API key not found for {self.model_key}")
                
                if self.model_key == "azure":
                    # Get Azure OpenAI configuration
                    api_base = os.environ.get(model_config.get("api_base_env"))
                    api_version = model_config.get("api_version")
                    deployment = model_config.get("deployment_name")
                    
                    if not all([api_base, api_version, deployment]):
                        log_message("Missing Azure configuration parameters", True)
                        raise ValueError("Missing Azure configuration parameters")
                    
                    # Initialize Azure OpenAI for graph extraction
                    from langchain_openai import AzureChatOpenAI
                    llm = AzureChatOpenAI(
                        temperature=0.2,  # Slightly higher temperature for creative extraction
                        azure_deployment=deployment,
                        openai_api_key=api_key,
                        azure_endpoint=api_base,
                        api_version=api_version,
                        max_tokens=4000   # Legacy hardcoded value - will be overridden by token profile
                    )
                    log_message("Using Azure OpenAI for knowledge graph extraction")
                elif self.model_key == "openai":
                    # Initialize OpenAI for graph extraction
                    from langchain_openai import ChatOpenAI
                    model_name = model_config.get("model_name", "gpt-4o-mini")
                    llm = ChatOpenAI(
                        api_key=api_key,
                        model=model_name,
                        temperature=0.2,  # Slightly higher temperature for creative extraction
                        max_tokens=4000   # Legacy hardcoded value - will be overridden by token profile
                    )
                    log_message("Using OpenAI for knowledge graph extraction")
                else:
                    log_message(f"Unsupported model provider: {self.model_key}", True)
                    raise ValueError(f"Unsupported model provider: {self.model_key}")
            except Exception as e:
                log_message(f"Error initializing OpenAI LLM: {str(e)}", True)
                try:
                    from langchain_community.chat_models import ChatOllama
                    llm = ChatOllama(model="llama3", temperature=0)
                    log_message("Using Ollama for knowledge graph extraction")
                except Exception as ollama_err:
                    log_message(f"[KG INGESTION] [ERROR] Error initializing Ollama LLM: {str(ollama_err)}", True)
                    log_message(f"[KG INGESTION] [ERROR] No suitable LLM available for graph transformation for document {document_id}", True)
                    # Still create the document node at minimum
                    with self.driver.session(database=self.database) as session:
                        session.run("""
                        MERGE (d:Document {document_id: $doc_id, db_name: $db_name})
                        SET d.title = $title,
                            d.content = $content,
                            d.updated_at = datetime()
                        """, doc_id=document_id, title=title, content=content, db_name=self.db_name)
                        log_message(f"[KG INGESTION] [WARNING] Created placeholder document node for {document_id} - no LLM available for KG extraction")
                    return False
            
            # Create graph transformer and convert documents
            if llm:
                try:
                    # Define graph schema with allowed nodes and relationships
                    allowed_nodes = ["Person", "Organization", "Location", "Concept", "Technology", "Event", 
                                   "Process", "Product", "Publication", "ResearchField", "Award", "Date", "Skill"]
                    
                    # Define relationships as source-type-target tuples for more precise structure
                    allowed_relationships = [
                        ("Person", "WORKS_FOR", "Organization"),
                        ("Person", "KNOWS", "Person"),
                        ("Person", "DEVELOPED", "Technology"),
                        ("Person", "AUTHOR_OF", "Publication"),
                        ("Person", "RESEARCHES", "ResearchField"),
                        ("Person", "BORN_IN", "Date"),
                        ("Person", "DIED_IN", "Date"),
                        ("Person", "WON", "Award"),
                        ("Person", "HAS_AWARD", "Award"),
                        ("Person", "PRODUCED", "Skill"),
                        ("Organization", "LOCATED_IN", "Location"),
                        ("Organization", "DEVELOPS", "Technology"),
                        ("Organization", "COLLABORATES_WITH", "Organization"),
                        ("Publication", "CITES", "Publication"),
                        ("Publication", "RELATES_TO", "Concept"),
                        ("Technology", "USED_IN", "Process"),
                        ("Product", "USES", "Technology"),
                        ("Concept", "RELATED_TO", "Concept"),
                        ("ResearchField", "SUBFIELD_OF", "ResearchField")
                    ]
                    
                    # Define node properties to capture
                    node_properties = ["name", "description", "date", "url", "role", "field", "type", 
                                     "category", "birth_date", "death_date", "nationality"]
                    
                    # Define relationship properties to capture
                    relationship_properties = ["start_date", "end_date", "strength", "source", "context"]
                    
                    # Create transformer with defined schema
                    llm_transformer = LLMGraphTransformer(
                        llm=llm,
                        allowed_nodes=allowed_nodes,
                        allowed_relationships=allowed_relationships,
                        node_properties=node_properties,
                        relationship_properties=relationship_properties,
                        strict_mode=False  # Allow more flexible extraction
                    )
                    
                    # Convert documents to graph format - optimize by limiting chunks
                    # Process only a subset of chunks to improve speed
                    max_chunks = min(len(chunks), 5)  # Process at most 5 chunks to improve speed while maintaining quality
                    log_message(f"Processing {max_chunks} chunks out of {len(chunks)} for knowledge graph extraction")
                    
                    # Process parallel in smaller batches for better performance
                    graph_documents = llm_transformer.convert_to_graph_documents(chunks[:max_chunks])
                    
                    # Log extracted entities and relationships from all graph documents
                    for i, graph_doc in enumerate(graph_documents):
                        has_nodes = hasattr(graph_doc, 'nodes') and bool(graph_doc.nodes)
                        has_relationships = hasattr(graph_doc, 'relationships') and bool(graph_doc.relationships)
                        
                        # Log entities
                        if has_nodes:
                            chunk_entities = []
                            for node in graph_doc.nodes:
                                node_id = getattr(node, 'id', None)
                                node_name = node.properties.get('name') if hasattr(node, 'properties') and node.properties else None
                                node_type = node.type if hasattr(node, 'type') else "Entity"
                                entity_info = {
                                    'id': node_id,
                                    'name': node_name,
                                    'type': node_type
                                }
                                chunk_entities.append(entity_info)
                                extracted_entities.append(entity_info)
                                total_entities_extracted += 1
                            
                            log_message(f"[KG INGESTION] Chunk {i}: Extracted {len(chunk_entities)} entities")
                            for entity in chunk_entities:
                                log_message(f"[KG INGESTION]   - Entity: {entity['type']} - {entity['name'] or entity['id']}")
                        
                        # Log relationships
                        if has_relationships:
                            chunk_relationships = []
                            for rel in graph_doc.relationships:
                                if (hasattr(rel, 'source') and hasattr(rel.source, 'id') and 
                                    hasattr(rel, 'target') and hasattr(rel.target, 'id')):
                                    source_id = rel.source.id
                                    target_id = rel.target.id
                                    rel_type = rel.type if hasattr(rel, 'type') else "RELATED_TO"
                                    relationship_info = {
                                        'source': source_id,
                                        'target': target_id,
                                        'type': rel_type
                                    }
                                    chunk_relationships.append(relationship_info)
                                    extracted_relationships.append(relationship_info)
                                    total_relationships_extracted += 1
                            
                            log_message(f"[KG INGESTION] Chunk {i}: Extracted {len(chunk_relationships)} relationships")
                            for rel in chunk_relationships:
                                log_message(f"[KG INGESTION]   - Relationship: {rel['source']} --[{rel['type']}]--> {rel['target']}")
                    
                    # Log summary of extraction
                    if total_entities_extracted == 0:
                        log_message(f"[KG INGESTION] [WARNING] No entities extracted from document {document_id}")
                    else:
                        log_message(f"[KG INGESTION] Total entities extracted: {total_entities_extracted}")
                    
                    if total_relationships_extracted == 0:
                        log_message(f"[KG INGESTION] [WARNING] No relationships extracted from document {document_id}")
                    else:
                        log_message(f"[KG INGESTION] Total relationships extracted: {total_relationships_extracted}")
                    
                    # Add to graph database with batch processing
                    with self.driver.session(database=self.database) as session:
                        # First, create the base document node to connect everything
                        session.run("""
                        MERGE (d:Document {document_id: $doc_id, db_name: $db_name})
                        SET d.title = $title,
                            d.content = $content,
                            d.updated_at = datetime()
                        """, doc_id=document_id, title=title, content=content, db_name=self.db_name)
                        
                        # Create top-k similarity links instead of ALL_DOCUMENTS mesh
                        # This ensures meaningful document-to-document edges without creating graph noise
                        self._create_similarity_links(document_id, self.db_name, max_links=5)
                        
                        # Process graph documents - use transactions for batching
                        def create_kg_tx(tx, graph_doc, doc_id, chunk_idx):
                            nodes_created = {}
                            created_kg_nodes = False
                            chunk_entities_written = 0
                            chunk_relationships_written = 0
                            # Create entity nodes
                            if hasattr(graph_doc, 'nodes') and graph_doc.nodes:
                                def normalize_value(val):
                                    if isinstance(val, str):
                                        normalized = val.strip().lower()
                                        # If the normalized value is too long, use a hash
                                        if len(normalized) > 100:
                                            import hashlib
                                            return hashlib.md5(normalized.encode('utf-8')).hexdigest()
                                        return normalized
                                    return val
                                for node in graph_doc.nodes:
                                    # Normalize entity properties
                                    node_id = getattr(node, 'id', None)
                                    node_name = node.properties.get('name') if hasattr(node, 'properties') and node.properties else None
                                    node_title = node.properties.get('title') if hasattr(node, 'properties') and node.properties else None
                                    main_value = normalize_value(node_id or node_name or node_title or "Unknown")
                                    node_properties = {}
                                    # Set all three properties to the main value if not present, normalized
                                    node_properties['id'] = normalize_value(node_id) or main_value
                                    node_properties['name'] = normalize_value(node_name) or main_value
                                    node_properties['title'] = normalize_value(node_title) or main_value
                                    # Add any other properties, normalized
                                    if hasattr(node, 'properties') and node.properties:
                                        for key, value in node.properties.items():
                                            if key not in ('id', 'name', 'title') and isinstance(value, (str, int, float, bool)):
                                                node_properties[key] = normalize_value(value)
                                    node_type = node.type if hasattr(node, 'type') else "Entity"
                                    # Sanitize node type for use as label
                                    sanitized_type = self._sanitize_entity_type(node_type)
                                    # Use dynamic labels: both __Entity__ for indexing and semantic type for queries
                                    # Use MERGE with ON CREATE and ON MATCH to handle existing entities properly
                                    query = f"""
                                    MERGE (e:__Entity__ {{id: $node_id, db_name: $db_name}})
                                    ON CREATE SET e:{sanitized_type},
                                                  e.node_type = $node_type,
                                                  e += $props,
                                                  e.updated_at = datetime()
                                    ON MATCH SET e:{sanitized_type},
                                                 e.node_type = $node_type,
                                                 e += $props,
                                                 e.updated_at = datetime()
                                    WITH e
                                    MATCH (d:Document {{document_id: $doc_id, db_name: $db_name}})
                                    MERGE (d)-[:CONTAINS]->(e)
                                    """
                                    try:
                                        tx.run(query, node_id=node_properties['id'], node_type=node_type,
                                             props=node_properties, doc_id=doc_id, db_name=self.db_name)
                                        nodes_created[node_properties['id']] = node_type
                                        created_kg_nodes = True
                                        chunk_entities_written += 1
                                    except Exception as entity_error:
                                        # Log the error but continue processing other entities
                                        log_message(f"[KG INGESTION] [ERROR] Error creating entity {node_properties['id']}: {str(entity_error)}", True)
                                        # Still mark as created to avoid breaking the flow
                                        nodes_created[node_properties['id']] = node_type
                                        created_kg_nodes = True
                                    # Note: Chunk-to-Entity linking is handled by the vector store
                                    # when chunks are created with actual content
                            # Create relationships in batch if nodes were created
                            if created_kg_nodes and hasattr(graph_doc, 'relationships') and graph_doc.relationships:
                                for rel in graph_doc.relationships:
                                    if (hasattr(rel, 'source') and hasattr(rel.source, 'id') and 
                                        hasattr(rel, 'target') and hasattr(rel.target, 'id')):
                                        source_id = rel.source.id
                                        target_id = rel.target.id
                                        rel_type = rel.type if hasattr(rel, 'type') else "RELATED_TO"
                                        if source_id in nodes_created and target_id in nodes_created:
                                            rel_properties = {}
                                            if hasattr(rel, 'properties'):
                                                for key, value in rel.properties.items():
                                                    if isinstance(value, (str, int, float, bool)):
                                                        rel_properties[key] = value
                                            
                                            # Sanitize relationship type for use as Neo4j relationship type
                                            sanitized_rel_type = self._sanitize_relationship_type(rel_type)
                                            
                                            query = f"""
                                            MATCH (source:`__Entity__` {{id: $source_id, db_name: $db_name}})
                                            MATCH (target:`__Entity__` {{id: $target_id, db_name: $db_name}})
                                            WHERE source <> target
                                            MERGE (source)-[r:{sanitized_rel_type}]->(target)
                                            ON CREATE SET r.type = $rel_type,
                                                          r += $props,
                                                          r.updated_at = datetime()
                                            ON MATCH SET r.type = $rel_type,
                                                         r += $props,
                                                         r.updated_at = datetime()
                                            """
                                            try:
                                                tx.run(query, source_id=source_id, target_id=target_id, 
                                                     rel_type=rel_type, props=rel_properties, db_name=self.db_name)
                                                chunk_relationships_written += 1
                                            except Exception as rel_error:
                                                # Log the error but continue processing other relationships
                                                log_message(f"[KG INGESTION] [ERROR] Error creating relationship {rel_type} between {source_id} and {target_id}: {str(rel_error)}", True)
                            return created_kg_nodes, chunk_entities_written, chunk_relationships_written
                        # Process each graph document with its own transaction
                        for chunk_idx, graph_doc in enumerate(graph_documents):
                            if not (hasattr(graph_doc, 'nodes') and graph_doc.nodes):
                                continue
                            result = session.write_transaction(create_kg_tx, graph_doc, document_id, chunk_idx)
                            if isinstance(result, tuple):
                                created, chunk_entities_written, chunk_relationships_written = result
                            else:
                                created = result
                                chunk_entities_written = 0
                                chunk_relationships_written = 0
                            
                            if created:
                                log_message(f"[KG INGESTION] Chunk {chunk_idx}: Wrote {chunk_entities_written} entities and {chunk_relationships_written} relationships to Neo4j")
                                total_entities_written += chunk_entities_written
                                total_relationships_written += chunk_relationships_written
                    
                    # Log final summary of KG ingestion
                    log_message(f"[KG INGESTION] [SUMMARY] Document {document_id} ({self.db_name}):")
                    log_message(f"[KG INGESTION]   - Entities extracted: {total_entities_extracted}, written: {total_entities_written}")
                    log_message(f"[KG INGESTION]   - Relationships extracted: {total_relationships_extracted}, written: {total_relationships_written}")
                    
                    if total_entities_written == 0:
                        log_message(f"[KG INGESTION] [WARNING] No entities were successfully written to Neo4j for document {document_id}")
                    
                    if total_relationships_written == 0:
                        log_message(f"[KG INGESTION] [WARNING] No relationships were successfully written to Neo4j for document {document_id}")
                    
                    log_message(f"[KG INGESTION] Knowledge graph ingestion completed for document {document_id}")
                
                    return True
                except Exception as e:
                    log_message(f"[KG INGESTION] [ERROR] Error in knowledge graph processing for document {document_id}: {str(e)}", True)
                    log_message(f"[KG INGESTION] [ERROR] Traceback: {traceback.format_exc()}", True)
                    # Create basic document node anyway
                    with self.driver.session(database=self.database) as session:
                        session.run("""
                        MERGE (d:Document {document_id: $doc_id, db_name: $db_name})
                        SET d.title = $title,
                            d.content = $content,
                            d.updated_at = datetime()
                        """, doc_id=document_id, title=title, content=content, db_name=self.db_name)
                    log_message(f"[KG INGESTION] [ERROR] Created placeholder document node for {document_id} due to processing failure")
                    return False
            
            log_message(f"[KG INGESTION] [WARNING] No LLM available for knowledge graph extraction for document {document_id}")
            return False
        except Exception as e:
            log_message(f"[KG INGESTION] [ERROR] Critical error in knowledge graph processing for document {document_id}: {str(e)}", True)
            log_message(f"[KG INGESTION] [ERROR] Critical traceback: {traceback.format_exc()}", True)
            return False

    def cleanup_old_documents_without_db_name(self):
        try:
            with self.driver.session(database=self.database) as session:
                session.run("MATCH (d:Document) WHERE NOT EXISTS(d.db_name) DETACH DELETE d")
                session.run("MATCH (c:Chunk) WHERE NOT EXISTS(c.db_name) DETACH DELETE c")
                session.run("MATCH (e:__Entity__) WHERE NOT EXISTS(e.db_name) DETACH DELETE e")
            log_message("Cleaned up old nodes without db_name property.")
        except Exception as e:
            log_message(f"Error cleaning up old nodes: {str(e)}", True)
    
    def _create_similarity_links(self, document_id, db_name, max_links=5):
        """Create top-k similarity links between documents instead of ALL_DOCUMENTS mesh"""
        try:
            with self.driver.session(database=self.database) as session:
                session.run("""
                MATCH (d:Document {document_id: $doc_id, db_name: $db_name})
                MATCH (other:Document {db_name: $db_name})
                WHERE other.document_id <> $doc_id AND other.document_id <> 'placeholder'
                WITH d, other, 
                     // Simple similarity based on title overlap
                     size([word IN split(toLower(d.title), ' ') WHERE word IN split(toLower(other.title), ' ')]) as similarity
                ORDER BY similarity DESC
                LIMIT $max_links
                MERGE (d)-[:SIMILAR_TO {similarity: similarity, updated_at: datetime()}]->(other)
                """, doc_id=document_id, db_name=db_name, max_links=max_links)
        except Exception as e:
            log_message(f"Error creating similarity links: {str(e)}", True)
    
    def _sanitize_relationship_type(self, rel_type):
        """Sanitize relationship type for use as Neo4j relationship type"""
        if not rel_type:
            return "RELATED_TO"
        
        # Sanitize the relationship type
        sanitized = rel_type.replace(' ', '_').replace('-', '_').replace('.', '_').upper()
        
        # Remove any non-alphanumeric characters except underscores
        import re
        sanitized = re.sub(r'[^A-Z0-9_]', '', sanitized)
        
        # Ensure it's not too long and not empty
        if len(sanitized) > 50 or not sanitized:
            return "RELATED_TO"
        
        return sanitized
    
    def _sanitize_entity_type(self, entity_type):
        """Sanitize entity type for use as Neo4j label"""
        if not entity_type:
            return "ENTITY"
        
        # Sanitize the entity type
        sanitized = entity_type.replace(' ', '_').replace('-', '_').replace('.', '_').upper()
        
        # Remove any non-alphanumeric characters except underscores
        import re
        sanitized = re.sub(r'[^A-Z0-9_]', '', sanitized)
        
        # Ensure it's not too long and not empty
        if len(sanitized) > 50 or not sanitized:
            return "ENTITY"
        
        return sanitized

    def delete_everything(self):
        """Delete ALL nodes, relationships, constraints, and indexes from the Neo4j database (irreversible)"""
        try:
            if not self.connected:
                log_message("Neo4j connection not available", True)
                return False
            with self.driver.session(database=self.database) as session:
                # Drop all constraints
                constraints = session.run("CALL db.constraints() YIELD name RETURN name").values()
                for (name,) in constraints:
                    try:
                        session.run(f"DROP CONSTRAINT {name}")
                        log_message(f"Dropped constraint: {name}")
                    except Exception as e:
                        log_message(f"Error dropping constraint {name}: {str(e)}", True)
                # Drop all indexes
                indexes = session.run("CALL db.indexes() YIELD name RETURN name").values()
                for (name,) in indexes:
                    try:
                        session.run(f"DROP INDEX {name}")
                        log_message(f"Dropped index: {name}")
                    except Exception as e:
                        log_message(f"Error dropping index {name}: {str(e)}", True)
                # Delete all nodes and relationships
                session.run("MATCH (n) DETACH DELETE n")
            log_message("ALL nodes, relationships, constraints, and indexes deleted from Neo4j database!")
            return True
        except Exception as e:
            log_message(f"Error deleting EVERYTHING from Neo4j: {str(e)}", True)
            return False



# Override IsDisplayAvailable to always return True
wx.PyApp.IsDisplayAvailable = lambda _: True

# Custom event for updating UI from threads
ResponseEvent, EVT_RESPONSE = wx.lib.newevent.NewEvent()
StreamEvent, EVT_STREAM = wx.lib.newevent.NewEvent()  # New event for streaming updates
DbInitEvent, EVT_DB_INIT = wx.lib.newevent.NewEvent()  # New event for DB initialization

# Class for managing the embedded Neo4j server
class EmbeddedNeo4jServer:
    NEO4J_VERSION = "4.4.30"  # Using a stable LTS version
    NEO4J_PORT = 7687  # Default Bolt port
    
    def __init__(self, base_path=None):
        # Use stable data path for Neo4j database
        self.base_path = base_path or APP_PATH
        self.server_dir = os.path.join(DB_ROOT, "neo4j-server")
        self.data_dir = os.path.join(DB_ROOT, "data")
        self.logs_dir = os.path.join(DB_ROOT, "logs")
        self.process = None
        self.running = False
        
        # Create directories
        os.makedirs(self.server_dir, exist_ok=True)
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.logs_dir, exist_ok=True)
        
        # Register cleanup function
        atexit.register(self.stop)
        
    def check_java_version(self):
        """Check if compatible Java version is installed"""
        try:
            # First check for bundled JRE
            if self.check_bundled_jre():
                log_message("Found bundled JRE for Neo4j")
                return True
                
            # Check system Java
            try:
                java_cmd = "java"
                
                # Run java -version and capture output
                proc = subprocess.run(
                    [java_cmd, "-version"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True
                )
                
                # Combine stdout and stderr since java -version outputs to stderr
                output = proc.stdout + proc.stderr
                
                if proc.returncode != 0:
                    log_message(f"Java check failed with return code {proc.returncode}", True)
                    log_message(f"Java error output: {output}", True)
                    return False
                
                # Extract version information
                log_message(f"Java version output: {output}")
                
                # Check if this is a compatible version (Java 11+)
                if "version" in output:
                    version_pattern = r'version "([^"]+)"'
                    matches = re.search(version_pattern, output)
                    
                    if matches:
                        version = matches.group(1)
                        log_message(f"Found Java version: {version}")
                        
                        # Check major version
                        # Look for patterns like "11.x.x" or "1.8.x"
                        major_version_pattern = r'(\d+)[\._]'
                        major_matches = re.search(major_version_pattern, version)
                        
                        if major_matches:
                            major_version = int(major_matches.group(1))
                            
                            # Neo4j 4.4 requires Java 11 or higher
                            if major_version >= 11:
                                log_message(f"Java version {major_version} is compatible with Neo4j")
                                return True
                            else:
                                log_message(f"Java version {major_version} is not compatible with Neo4j (needs 11+)", True)
                                return False
                
                log_message("Could not determine Java version, will attempt to use anyway")
                return True
                
            except Exception as e:
                log_message(f"Error checking Java version: {str(e)}", True)
                return False
                
        except Exception as e:
            log_message(f"Error in Java version check: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return False
    
    def install_java(self):
        """Download and install Java 11 for Neo4j"""
        try:
            log_message("Starting Java 11 installation for Neo4j...")
            
            # Create jre directory if it doesn't exist
            jre_dir = os.path.join(self.base_path, "jre")
            os.makedirs(jre_dir, exist_ok=True)
            
            # Determine download URL based on system architecture
            system = platform.system().lower()
            machine = platform.machine().lower()
            
            # Create a temporary directory for download
            with tempfile.TemporaryDirectory() as tmp_dir:
                if system == "darwin":  # macOS
                    if "arm" in machine or "aarch64" in machine:  # Apple Silicon
                        url = "https://github.com/adoptium/temurin11-binaries/releases/download/jdk-11.0.21%2B9/OpenJDK11U-jre_aarch64_mac_hotspot_11.0.21_9.tar.gz"
                    else:  # Intel Mac
                        url = "https://github.com/adoptium/temurin11-binaries/releases/download/jdk-11.0.21%2B9/OpenJDK11U-jre_x64_mac_hotspot_11.0.21_9.tar.gz"
                    
                    archive_path = os.path.join(tmp_dir, "openjdk-11-jre.tar.gz")
                elif system == "windows":  # Windows
                    url = "https://github.com/adoptium/temurin11-binaries/releases/download/jdk-11.0.21%2B9/OpenJDK11U-jre_x64_windows_hotspot_11.0.21_9.zip"
                    archive_path = os.path.join(tmp_dir, "openjdk-11-jre.zip")
                elif system == "linux":  # Linux
                    if "arm" in machine or "aarch64" in machine:  # ARM
                        url = "https://github.com/adoptium/temurin11-binaries/releases/download/jdk-11.0.21%2B9/OpenJDK11U-jre_aarch64_linux_hotspot_11.0.21_9.tar.gz"
                    else:  # x86_64
                        url = "https://github.com/adoptium/temurin11-binaries/releases/download/jdk-11.0.21%2B9/OpenJDK11U-jre_x64_linux_hotspot_11.0.21_9.tar.gz"
                    archive_path = os.path.join(tmp_dir, "openjdk-11-jre.tar.gz")
                else:
                    log_message(f"Unsupported platform: {system} {machine}", True)
                    return False
                
                # 1. Download the JRE
                log_message(f"Downloading Java 11 JRE from {url}")
                try:
                    response = requests.get(url, stream=True)
                    if response.status_code != 200:
                        log_message(f"Failed to download Java JRE: HTTP {response.status_code}", True)
                        return False
                    
                    with open(archive_path, 'wb') as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)
                    
                    log_message("Java 11 JRE download complete")
                except Exception as e:
                    log_message(f"Error downloading Java JRE: {str(e)}", True)
                    return False
                
                # 2. Extract the archive
                log_message(f"Extracting Java 11 JRE to {jre_dir}")
                try:
                    # If jre directory already exists, remove it first
                    if os.path.exists(jre_dir):
                        shutil.rmtree(jre_dir)
                    os.makedirs(jre_dir, exist_ok=True)
                    
                    if archive_path.endswith('.tar.gz'):
                        with tarfile.open(archive_path, 'r:gz') as tar:
                            # Create a temporary extraction directory
                            extract_dir = os.path.join(tmp_dir, "extracted")
                            os.makedirs(extract_dir, exist_ok=True)
                            tar.extractall(extract_dir)
                            
                            # Find the JRE directory (usually there's a single top-level directory)
                            extracted_dirs = [d for d in os.listdir(extract_dir) if os.path.isdir(os.path.join(extract_dir, d))]
                            if not extracted_dirs:
                                log_message("No directories found in extracted archive", True)
                                return False
                            
                            # Move the contents to the Java directory
                            src_dir = os.path.join(extract_dir, extracted_dirs[0])
                            
                            # On macOS, preserve the special directory structure
                            if system == "darwin" and os.path.exists(os.path.join(src_dir, "Contents")):
                                # This is a macOS .jdk package structure
                                for item in os.listdir(src_dir):
                                    shutil.move(os.path.join(src_dir, item), os.path.join(jre_dir, item))
                            else:
                                # Standard structure
                                shutil.copytree(src_dir, jre_dir, dirs_exist_ok=True)
                    
                    elif archive_path.endswith('.zip'):
                        with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                            # Create a temporary extraction directory
                            extract_dir = os.path.join(tmp_dir, "extracted")
                            os.makedirs(extract_dir, exist_ok=True)
                            zip_ref.extractall(extract_dir)
                            
                            # Find the JRE directory
                            extracted_dirs = [d for d in os.listdir(extract_dir) if os.path.isdir(os.path.join(extract_dir, d))]
                            if not extracted_dirs:
                                log_message("No directories found in extracted archive", True)
                                return False
                            
                            # Move the contents to the Java directory
                            src_dir = os.path.join(extract_dir, extracted_dirs[0])
                            shutil.copytree(src_dir, jre_dir, dirs_exist_ok=True)
                    
                    log_message("Java 11 JRE extracted successfully")
                except Exception as e:
                    log_message(f"Error extracting Java JRE: {str(e)}", True)
                    log_message(traceback.format_exc(), True)
                    return False
                
                # 3. Make executables executable on Unix systems
                if system != "windows":
                    try:
                        # Determine the bin directory
                        if system == "darwin" and os.path.exists(os.path.join(jre_dir, "Contents", "Home", "bin")):
                            bin_dir = os.path.join(jre_dir, "Contents", "Home", "bin")
                        else:
                            bin_dir = os.path.join(jre_dir, "bin")
                        
                        if os.path.exists(bin_dir):
                            for file in os.listdir(bin_dir):
                                file_path = os.path.join(bin_dir, file)
                                if os.path.isfile(file_path):
                                    # Make executable
                                    os.chmod(file_path, 0o755)
                            log_message(f"Made Java executables executable in {bin_dir}")
                        else:
                            log_message(f"Bin directory not found at {bin_dir}", True)
                    except Exception as e:
                        log_message(f"Error setting executable permissions: {str(e)}", True)
                
                # 4. Verify installation
                java_bin = None
                if system == "darwin" and os.path.exists(os.path.join(jre_dir, "Contents", "Home", "bin", "java")):
                    java_bin = os.path.join(jre_dir, "Contents", "Home", "bin", "java")
                elif os.path.exists(os.path.join(jre_dir, "bin", "java")):
                    java_bin = os.path.join(jre_dir, "bin", "java")
                elif system == "windows" and os.path.exists(os.path.join(jre_dir, "bin", "java.exe")):
                    java_bin = os.path.join(jre_dir, "bin", "java.exe")
                
                if not java_bin or not os.path.exists(java_bin):
                    log_message("Java executable not found in installed JRE", True)
                    return False
                
                # Test the Java installation
                try:
                    result = subprocess.run(
                        [java_bin, "-version"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True
                    )
                    version_output = result.stdout + result.stderr
                    log_message(f"Installed Java version: {version_output.strip()}")
                    
                    if "11." not in version_output and "11]" not in version_output:
                        log_message("Warning: Installed Java does not appear to be version 11", True)
                        return False
                    
                except Exception as e:
                    log_message(f"Error testing Java installation: {str(e)}", True)
                    return False
                
                # 5. Configure Neo4j to use the new Java
                try:
                    # Determine Java home directory
                    if system == "darwin" and os.path.exists(os.path.join(jre_dir, "Contents", "Home")):
                        java_home = os.path.join(jre_dir, "Contents", "Home")
                    else:
                        java_home = jre_dir
                    
                    # Set environment variables
                    os.environ["JAVA_HOME"] = java_home
                    path_separator = ";" if system == "windows" else ":"
                    os.environ["PATH"] = os.path.join(java_home, "bin") + path_separator + os.environ.get("PATH", "")
                    
                    # Create Neo4j configuration directory if it doesn't exist
                    neo4j_conf_dir = os.path.join(self.server_dir, "conf")
                    os.makedirs(neo4j_conf_dir, exist_ok=True)
                    
                    # Create wrapper configuration file
                    wrapper_conf = os.path.join(neo4j_conf_dir, "neo4j-wrapper.conf")
                    with open(wrapper_conf, 'w') as f:
                        f.write("# Neo4j wrapper configuration\n")
                        f.write("# Automatically configured by RAG Assistant Bot\n\n")
                        # Escape backslashes on Windows
                        if system == "windows":
                            java_bin_esc = java_bin.replace("\\", "\\\\")
                            java_home_esc = java_home.replace("\\", "\\\\")
                        else:
                            java_bin_esc = java_bin
                            java_home_esc = java_home
                        f.write(f"wrapper.java.command={java_bin_esc}\n")
                        f.write(f"wrapper.java.additional=-Djava.util.logging.manager=org.apache.logging.log4j.jul.LogManager\n")
                        f.write(f"wrapper.java.additional=-Dfile.encoding=UTF-8\n")
                        f.write(f"wrapper.java.additional=-XX:+UseG1GC\n")
                        f.write(f"wrapper.java.additional=-XX:-OmitStackTraceInFastThrow\n")
                        f.write(f"wrapper.java.additional=-XX:+AlwaysPreTouch\n")
                        f.write(f"wrapper.java.additional=-XX:+UnlockExperimentalVMOptions\n")
                        f.write(f"wrapper.java.additional=-XX:+TrustFinalNonStaticFields\n")
                        f.write(f"wrapper.java.additional=-XX:+DisableExplicitGC\n")
                        f.write(f"wrapper.java.additional=-XX:MaxInlineLevel=15\n")
                        f.write(f"wrapper.java.additional=-Djava.home={java_home_esc}\n")
                        f.write(f"wrapper.java.additional=-Dneo4j.ext.udc.source=zip\n")
                        f.write(f"wrapper.java.additional=-Dneo4j.home={self.server_dir}\n")
                    
                    # Create jvm.options file
                    jvm_options = os.path.join(neo4j_conf_dir, "jvm.options")
                    with open(jvm_options, 'w') as f:
                        f.write("-XX:+UseG1GC\n")
                        f.write("-XX:-OmitStackTraceInFastThrow\n")
                        f.write("-XX:+AlwaysPreTouch\n")
                        f.write("-XX:+UnlockExperimentalVMOptions\n")
                        f.write("-XX:+TrustFinalNonStaticFields\n")
                        f.write("-XX:+DisableExplicitGC\n")
                        f.write("-XX:MaxInlineLevel=15\n")
                        f.write("-Djava.awt.headless=true\n")
                        f.write(f"-Djava.home={java_home_esc}\n")
                        f.write("-Djava.util.logging.manager=org.apache.logging.log4j.jul.LogManager\n")
                        f.write("-Dfile.encoding=UTF-8\n")
                    
                    # Update neo4j.conf to use the new Java
                    neo4j_conf = os.path.join(neo4j_conf_dir, "neo4j.conf")
                    if os.path.exists(neo4j_conf):
                        with open(neo4j_conf, 'r') as f:
                            conf_lines = f.readlines()
                        
                        # Update or add Java-related settings
                        java_settings_added = False
                        with open(neo4j_conf, 'w') as f:
                            for line in conf_lines:
                                if line.strip().startswith("dbms.jvm.additional="):
                                    continue  # Skip existing Java settings
                                f.write(line)
                            
                            if not java_settings_added:
                                f.write("\n# Java settings\n")
                                f.write(f"dbms.jvm.java.home={java_home_esc}\n")
                                f.write(f"dbms.jvm.additional=-Djava.home={java_home_esc}\n")
                                f.write("dbms.jvm.additional=-XX:+UseG1GC\n")
                                f.write("dbms.jvm.additional=-XX:-OmitStackTraceInFastThrow\n")
                                f.write("dbms.jvm.additional=-XX:+AlwaysPreTouch\n")
                                f.write("dbms.jvm.additional=-XX:+UnlockExperimentalVMOptions\n")
                                f.write("dbms.jvm.additional=-XX:+TrustFinalNonStaticFields\n")
                                f.write("dbms.jvm.additional=-XX:+DisableExplicitGC\n")
                                f.write("dbms.jvm.additional=-XX:MaxInlineLevel=15\n")
                                f.write("dbms.jvm.additional=-Djava.awt.headless=true\n")
                                f.write("dbms.jvm.additional=-Djava.util.logging.manager=org.apache.logging.log4j.jul.LogManager\n")
                                f.write("dbms.jvm.additional=-Dfile.encoding=UTF-8\n")
                    
                    log_message("Neo4j configuration updated to use Java 11")
                    return True
                    
                except Exception as e:
                    log_message(f"Error configuring Neo4j to use Java 11: {str(e)}", True)
                    log_message(traceback.format_exc(), True)
                    return False
                
        except Exception as e:
            log_message(f"Error during Java installation: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return False
    
    def download_if_needed(self):
        """Download Neo4j server if it doesn't exist"""
        try:
            # Check if Neo4j is already installed
            if self._is_neo4j_installed():
                log_message(f"Neo4j server already installed at {self.server_dir}")
                return True
                
            log_message(f"Downloading Neo4j {self.NEO4J_VERSION}...")
            
            # Determine download URL based on system
            system = platform.system().lower()
            if system == "windows":
                url = f"https://dist.neo4j.org/neo4j-community-{self.NEO4J_VERSION}-windows.zip"
                archive_path = os.path.join(DB_ROOT, "neo4j.zip")
            else:  # Linux or macOS
                url = f"https://dist.neo4j.org/neo4j-community-{self.NEO4J_VERSION}-unix.tar.gz"
                archive_path = os.path.join(DB_ROOT, "neo4j.tar.gz")
            
            # Download the archive
            response = requests.get(url, stream=True)
            if response.status_code != 200:
                log_message(f"Failed to download Neo4j: HTTP {response.status_code}", True)
                return False
                
            # Save the downloaded file
            with open(archive_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            log_message(f"Downloaded Neo4j to {archive_path}")
            
            # Extract the archive
            if system == "windows":
                with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                    zip_ref.extractall(DB_ROOT)
            else:
                with tarfile.open(archive_path, 'r:gz') as tar_ref:
                    tar_ref.extractall(DB_ROOT)
            
            # Rename the extracted directory
            extracted_dir = os.path.join(DB_ROOT, f"neo4j-community-{self.NEO4J_VERSION}")
            if os.path.exists(extracted_dir):
                if os.path.exists(self.server_dir):
                    shutil.rmtree(self.server_dir)
                shutil.move(extracted_dir, self.server_dir)
            
            # Remove the archive
            os.remove(archive_path)
            
            # Configure Neo4j
            self._configure_neo4j()
            
            log_message("Neo4j server installed successfully")
            return True
        except Exception as e:
            log_message(f"Error downloading Neo4j: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return False
    
    def _configure_neo4j(self):
        """Configure Neo4j settings"""
        try:
            config_path = os.path.join(self.server_dir, "conf", "neo4j.conf")
            if not os.path.exists(config_path):
                log_message(f"Neo4j config file not found at {config_path}", True)
                
                # Try to create config file from template
                template_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hooks", "neo4j.conf.template")
                if os.path.exists(template_path):
                    log_message("Using Neo4j config template")
                    shutil.copy2(template_path, config_path)
                else:
                    log_message("Neo4j config template not found, creating basic config")
                    config_dir = os.path.dirname(config_path)
                    os.makedirs(config_dir, exist_ok=True)
                
                # Create configuration with relative paths
                config_content = """# Neo4j configuration - auto-generated
# Using relative paths for better portability

# Database directory configuration
dbms.directories.data=../data
dbms.directories.plugins=../plugins
dbms.directories.logs=../logs
dbms.directories.import=../import
dbms.directories.lib=../lib
dbms.directories.run=../run
dbms.directories.metrics=../metrics
dbms.directories.transaction.logs.root=../data/transactions

# Default database settings
dbms.default_database=neo4j

# Memory settings
dbms.memory.heap.initial_size=512m
dbms.memory.heap.max_size=1g
dbms.memory.pagecache.size=512m

# Network connector configuration
dbms.connector.bolt.enabled=true
dbms.connector.bolt.listen_address=localhost:7687
dbms.connector.http.enabled=true
dbms.connector.http.listen_address=localhost:7474
dbms.connector.https.enabled=false

# Security configuration
dbms.security.auth_enabled=true
dbms.security.authentication_providers=native
dbms.security.authorization_providers=native
dbms.security.allow_csv_import_from_file_urls=true

# Authentication settings
dbms.security.auth_enabled=true
dbms.default_auth_provider=native
dbms.default_auth_realm=native
dbms.security.allow_csv_import_from_file_urls=true
dbms.security.procedures.unrestricted=apoc.*
dbms.security.procedures.allowlist=apoc.*
dbms.security.procedures.whitelist=apoc.*

# Performance settings
dbms.tx_state.memory_allocation=ON_HEAP
dbms.security.procedures.unrestricted=apoc.*
dbms.security.procedures.allowlist=apoc.*

# Additional optimizations
dbms.memory.pagecache.flush.buffer.enabled=true
dbms.memory.pagecache.flush.buffer.size_in_pages=100
dbms.transaction.concurrent.maximum=16
dbms.memory.transaction.global_max_size=512m
dbms.transaction.timeout=600s
dbms.connector.bolt.thread_pool_min_size=10
dbms.connector.bolt.thread_pool_max_size=40
"""
                with open(config_path, 'w') as f:
                    f.write(config_content)
                log_message("Neo4j configuration created with relative paths")
            else:
                # Read the configuration file
                with open(config_path, 'r') as f:
                    config_lines = f.readlines()
                
                # Modify the configuration
                new_config_lines = []
                for line in config_lines:
                    # Keep the relative paths as they are
                    if any(line.strip().startswith(f"dbms.directories.{d}=") for d in ["data", "plugins", "logs", "lib", "run", "metrics", "import", "transaction.logs.root"]):
                        new_config_lines.append(line)
                        continue
                    
                    # Configure other settings
                    if line.strip().startswith('#dbms.security.procedures.unrestricted='):
                        line = "dbms.security.procedures.unrestricted=apoc.*\n"
                    elif line.strip().startswith('#dbms.security.auth_enabled='):
                        line = "dbms.security.auth_enabled=true\n"
                    elif line.strip().startswith('#dbms.security.authentication_providers='):
                        line = "dbms.security.authentication_providers=native\n"
                    elif line.strip().startswith('#dbms.security.authorization_providers='):
                        line = "dbms.security.authorization_providers=native\n"
                    elif line.strip().startswith('#dbms.default_listen_address='):
                        line = "dbms.default_listen_address=localhost\n"
                    elif line.strip().startswith('dbms.connector.bolt.enabled='):
                        line = "dbms.connector.bolt.enabled=true\n"
                    elif line.strip().startswith('#dbms.connector.bolt.tls_level='):
                        line = "dbms.connector.bolt.tls_level=DISABLED\n"
                    elif line.strip().startswith('#dbms.connector.bolt.listen_address='):
                        line = f"dbms.connector.bolt.listen_address=localhost:{self.NEO4J_PORT}\n"
                    elif line.strip().startswith('#dbms.connector.http.enabled='):
                        line = "dbms.connector.http.enabled=true\n"
                    elif line.strip().startswith('#dbms.connector.http.listen_address='):
                        line = "dbms.connector.http.listen_address=localhost:7474\n"
                    elif line.strip().startswith('#dbms.memory.heap.initial_size='):
                        line = "dbms.memory.heap.initial_size=512m\n"
                    elif line.strip().startswith('#dbms.memory.heap.max_size='):
                        line = "dbms.memory.heap.max_size=1g\n"
                    elif line.strip().startswith('#dbms.memory.pagecache.size='):
                        line = "dbms.memory.pagecache.size=512m\n"
                    
                    new_config_lines.append(line)
                
                # Write the modified configuration
                with open(config_path, 'w') as f:
                    f.writelines(new_config_lines)
                
                log_message("Neo4j configured successfully with relative paths")
            return True
        except Exception as e:
            log_message(f"Error configuring Neo4j: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return False
    
    def start(self):
        """Start the Neo4j server process"""
        try:
            # If the server is already running, just return
            if self.running and self.process and self.process.poll() is None:
                log_message("Neo4j server is already running")
                return True
            
            # Check if Neo4j server is installed
            if not self._is_neo4j_installed():
                log_message("Neo4j server is not installed, downloading...")
                if not self.download_if_needed():
                    log_message("Failed to download Neo4j server", True)
                    return False
            
            # Check if Java is installed and compatible version
            if not self.check_java_version():
                log_message("Compatible Java version not found, attempting to install Java 11...")
                if not self.install_java():
                    log_message("Failed to install Java 11. Neo4j server cannot start", True)
                    return False
                log_message("Java 11 installed successfully, continuing with Neo4j startup")
            
            # Set initial password before starting
            if not self.set_initial_password():
                log_message("Failed to set initial password, but continuing startup...", True)

            # Fix Neo4j startup script on macOS before starting
            if platform.system().lower() == "darwin":
                self._fix_neo4j_startup_script()
                
            # Kill any stale Java/Neo4j processes
            self.kill_stale_processes()
            
            # Always preserve data by default
            os.environ['PRESERVE_NEO4J_DATA'] = 'True'
            
            # Create a preservation marker file
            preserve_marker = os.path.join(DB_ROOT, ".preserve")
            if not os.path.exists(preserve_marker):
                os.makedirs(os.path.dirname(preserve_marker), exist_ok=True)
                with open(preserve_marker, 'w') as f:
                    f.write("This file indicates that the Neo4j database should be preserved across restarts")
            
            # Only clean up lock files, never the actual data
            self.cleanup_database_files(preserve_data=True)
            
            log_message("Starting Neo4j server...")
            
            # Prepare environment with correct Java path
            env = os.environ.copy()
            
            # Check for bundled JRE and set JAVA_HOME if available
            bundled_jre = self.check_bundled_jre()
            if bundled_jre:
                if platform.system().lower() == "darwin":
                    # macOS JRE has a different structure
                    java_home = os.path.join(APP_PATH, "jre", "Contents", "Home")
                else:
                    # Windows and Linux use a simpler structure
                    java_home = os.path.join(APP_PATH, "jre")
                log_message(f"Setting JAVA_HOME to bundled JRE: {java_home}")
                env["JAVA_HOME"] = java_home
                # Use platform-specific path separator
                env["PATH"] = f"{os.path.join(java_home, 'bin')}{os.pathsep}{env.get('PATH', '')}"
            else:
                log_message("No bundled JRE found, using system Java")
            
            # Determine the correct start command based on platform
            if platform.system().lower() == "windows":
                cmd = [os.path.join(self.server_dir, "bin", "neo4j.bat"), "console"]
            else:
                cmd = [os.path.join(self.server_dir, "bin", "neo4j"), "console"]
            
            # Start the Neo4j process with the configured environment
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env
            )
            
            # Set initial startup wait time based on platform
            # All platforms may need more time for proper initialization
            startup_wait = 30  # Increased timeout for all platforms
            log_message(f"Waiting {startup_wait} seconds for Neo4j to start...")
            
            # Capture output during startup
            output_lines = []
            error_lines = []
            start_time = time.time()
            
            # Collect output for diagnostics while waiting for startup
            while time.time() - start_time < startup_wait:
                # Check if the process has exited
                if self.process.poll() is not None:
                    log_message("Neo4j process exited prematurely during startup", True)
                    break
                
                # Read any available output/error with timeout to avoid blocking
                if self.process.stdout:
                    try:
                        # Set stdout to non-blocking mode (platform specific)
                        if FCNTL_AVAILABLE:
                            # Unix-like systems
                            fd = self.process.stdout.fileno()
                            fl = fcntl.fcntl(fd, fcntl.F_GETFL)
                            fcntl.fcntl(fd, fcntl.F_SETFL, fl | os.O_NONBLOCK)
                            line = self.process.stdout.readline()
                        else:
                            # Windows or other platforms - use polling
                            # Check if data is available without blocking
                            rlist, _, _ = select.select([self.process.stdout], [], [], 0.1)
                            if rlist:
                                line = self.process.stdout.readline()
                            else:
                                line = ""
                        
                        if line:
                            output_lines.append(line.strip())
                    except (IOError, OSError, ValueError) as e:
                        # No data available or other issues
                        pass
                
                if self.process.stderr:
                    try:
                        # Set stderr to non-blocking mode (platform specific)
                        if FCNTL_AVAILABLE:
                            # Unix-like systems
                            fd = self.process.stderr.fileno()
                            fl = fcntl.fcntl(fd, fcntl.F_GETFL)
                            fcntl.fcntl(fd, fcntl.F_SETFL, fl | os.O_NONBLOCK)
                            line = self.process.stderr.readline()
                        else:
                            # Windows or other platforms - use polling
                            # Check if data is available without blocking
                            rlist, _, _ = select.select([self.process.stderr], [], [], 0.1)
                            if rlist:
                                line = self.process.stderr.readline()
                            else:
                                line = ""
                        
                        if line:
                            error_lines.append(line.strip())
                    except (IOError, OSError, ValueError) as e:
                        # No data available or other issues
                        pass
                
                # Sleep a bit to avoid CPU spinning
                time.sleep(0.1)
            
            # Check if process is still running
            if self.process.poll() is None:
                self.running = True
                log_message("Neo4j server started successfully")
                
                # Log collected output for diagnostics
                if output_lines:
                    log_message("Neo4j startup output:")
                    for line in output_lines:
                        log_message(f"  {line}")
                        
                if error_lines:
                    log_message("Neo4j startup errors:")
                    for line in error_lines:
                        log_message(f"  {line}", True)
                
                # Check if we can connect to the server with overall timeout
                try:
                    from neo4j import GraphDatabase
                    
                    # Try to establish a connection with retry
                    max_retries = 5
                    retry_delay = 2
                    connection_timeout = 30  # 30 second overall timeout
                    connection_start_time = time.time()
                    
                    for retry in range(max_retries):
                        # Check if we've exceeded the overall timeout
                        if time.time() - connection_start_time > connection_timeout:
                            log_message("Connection timeout exceeded while trying to connect to Neo4j", True)
                            # Kill the process to avoid hanging
                            if self.process and self.process.poll() is None:
                                try:
                                    self.process.kill()
                                    log_message("Killed Neo4j process due to connection timeout", True)
                                except:
                                    pass
                            self.running = False
                            return False
                        
                        try:
                            # Use a short timeout for the driver connection
                            driver = GraphDatabase.driver(
                                f"bolt://localhost:{self.NEO4J_PORT}", 
                                auth=("neo4j", "neo4j"),
                                connection_timeout=5  # 5 second connection timeout
                            )
                            # Test the connection with a quick query
                            with driver.session() as session:
                                session.run("RETURN 1", timeout=5)  # 5 second query timeout
                            driver.close()
                            log_message("Connected to Neo4j server successfully")
                            # Reset connection failure count on success
                            self._connection_failure_count = 0
                            return True
                        except Exception as e:
                            log_message(f"Connection attempt {retry+1}/{max_retries} failed: {str(e)}")
                            
                            # Check if we've exceeded the overall timeout
                            if time.time() - connection_start_time > connection_timeout:
                                log_message("Connection timeout exceeded during retry", True)
                                break
                                
                            time.sleep(retry_delay)
                    
                    # Increment connection failure count
                    if not hasattr(self, '_connection_failure_count'):
                        self._connection_failure_count = 1
                    else:
                        self._connection_failure_count += 1
                    
                    log_message(f"Failed to connect to Neo4j server after multiple attempts (failure count: {self._connection_failure_count})", True)
                    
                    # Kill the process if we couldn't connect to avoid hanging
                    if self.process and self.process.poll() is None:
                        try:
                            self.process.kill()
                            log_message("Killed Neo4j process due to connection failure", True)
                        except:
                            pass
                    self.running = False
                    return False
                except Exception as e:
                    log_message(f"Error testing Neo4j connection: {str(e)}", True)
                    # Continue anyway as the server might still be usable
                    return True
            else:
                # Process exited prematurely - collect output
                if self.process.stdout:
                    for line in self.process.stdout:
                        output_lines.append(line.strip())
                if self.process.stderr:
                    for line in self.process.stderr:
                        error_lines.append(line.strip())
                
                # Log the output for diagnostics
                if output_lines:
                    log_message("Neo4j output before failure:")
                    for line in output_lines:
                        log_message(f"  {line}")
                
                if error_lines:
                    log_message("Neo4j errors:")
                    for line in error_lines:
                        log_message(f"  {line}", True)
                else:
                    log_message("No specific error output from Neo4j", True)
                
                # Log the exit code
                log_message(f"Neo4j process exited with code: {self.process.returncode}", True)
                
                self.process = None
                self.running = False
                return False
        except Exception as e:
            log_message(f"Error starting Neo4j server: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            self.running = False
            return False
    
    def stop(self):
        """Stop the Neo4j server process"""
        try:
            if not self.running or not self.process:
                log_message("Neo4j server is not running")
                return True
            
            log_message("Stopping Neo4j server...")
            
            # First try a graceful shutdown
            if platform.system().lower() == "windows":
                stop_cmd = [os.path.join(self.server_dir, "bin", "neo4j.bat"), "stop"]
            else:
                stop_cmd = [os.path.join(self.server_dir, "bin", "neo4j"), "stop"]
            
            try:
                # Execute stop command with timeout
                subprocess.run(
                    stop_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=10
                )
                
                # Wait for process to exit
                for _ in range(10):
                    if self.process.poll() is not None:
                        log_message("Neo4j server stopped successfully")
                        self.process = None
                        self.running = False
                        return True
                    time.sleep(1)
            except Exception as e:
                log_message(f"Graceful shutdown failed: {str(e)}")
            
            # If graceful shutdown failed, terminate the process
            if self.process and self.process.poll() is None:
                log_message("Terminating Neo4j server process...")
                self.process.terminate()
                
                # Wait for process to terminate
                try:
                    self.process.wait(timeout=10)
                    log_message("Neo4j server terminated")
                except subprocess.TimeoutExpired:
                    # Force kill if termination timed out
                    log_message("Killing Neo4j server process...")
                    self.process.kill()
                    self.process.wait()
                    log_message("Neo4j server process killed")
            
            self.process = None
            self.running = False
            log_message("Neo4j server stopped")
            return True
        except Exception as e:
            log_message(f"Error stopping Neo4j server: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            # Set to not running even if there was an error
            self.running = False
            self.process = None
            return False
    
    def check_bundled_jre(self):
        """Check if we have a bundled JRE"""
        try:
            jre_dir = os.path.join(self.base_path, "jre")
            
            # Check for Java binary based on platform
            if platform.system().lower() == "darwin":
                # macOS JRE has a different structure
                macos_java_bin = os.path.join(jre_dir, "Contents", "Home", "bin", "java")
                if os.path.exists(macos_java_bin):
                    return True
                java_bin = os.path.join(jre_dir, "bin", "java")
                return os.path.exists(java_bin)
            elif platform.system().lower() == "windows":
                java_bin = os.path.join(jre_dir, "bin", "java.exe")
                return os.path.exists(java_bin)
            else:
                java_bin = os.path.join(jre_dir, "bin", "java")
                return os.path.exists(java_bin)
        except Exception as e:
            log_message(f"Error checking bundled JRE: {str(e)}", True)
            return False
    
    def _is_neo4j_installed(self):
        """Check if Neo4j is already installed"""
        # Check for bin directory with neo4j executable
        if platform.system().lower() == "windows":
            return os.path.exists(os.path.join(self.server_dir, "bin", "neo4j.bat"))
        else:
            return os.path.exists(os.path.join(self.server_dir, "bin", "neo4j"))
    
    def cleanup_database_files(self, preserve_data=False):
        """Clean up database files to avoid corruption issues"""
        try:
            # Check if we should preserve Neo4j data
            if preserve_data:
                log_message("Neo4j data preservation is enabled. Only removing lock files...")
                
                # Clean up store_lock files that can cause lock issues
                data_dir = self.data_dir
                if os.path.exists(data_dir):
                    # Remove only lock files that might be causing issues
                    for root, dirs, files in os.walk(data_dir):
                        for file in files:
                            if file == "store_lock" or file.endswith(".lock"):
                                lock_file = os.path.join(root, file)
                                try:
                                    os.remove(lock_file)
                                    log_message(f"Removed lock file: {lock_file}")
                                except Exception as e:
                                    log_message(f"Error removing lock file {lock_file}: {str(e)}", True)
                
                log_message("Lock files cleanup completed (database preserved)")
                return True
            
            # If not preserving data, proceed with full cleanup
            log_message("Cleaning up database files to resolve potential corruption...")
            
            # Clean up store_lock files that can cause lock issues
            data_dir = self.data_dir
            if os.path.exists(data_dir):
                # Remove store_lock files that might be causing issues
                for root, dirs, files in os.walk(data_dir):
                    for file in files:
                        if file == "store_lock" or file.endswith(".lock"):
                            lock_file = os.path.join(root, file)
                            try:
                                os.remove(lock_file)
                                log_message(f"Removed lock file: {lock_file}")
                            except Exception as e:
                                log_message(f"Error removing lock file {lock_file}: {str(e)}", True)
            
            # Remove databases directory
            db_dir = os.path.join(self.data_dir, "databases")
            if os.path.exists(db_dir):
                try:
                    shutil.rmtree(db_dir)
                    log_message("Removed databases directory")
                except Exception as e:
                    log_message(f"Error removing databases directory: {str(e)}", True)
            
            # Remove transactions directory
            tx_dir = os.path.join(self.data_dir, "transactions")
            if os.path.exists(tx_dir):
                try:
                    shutil.rmtree(tx_dir)
                    log_message("Removed transactions directory")
                except Exception as e:
                    log_message(f"Error removing transactions directory: {str(e)}", True)
                    
            # Wait a moment to ensure file system operations complete
            time.sleep(1)
            
            log_message("Database cleanup completed")
            return True
        except Exception as e:
            log_message(f"Error during database cleanup: {str(e)}", True)
            return False

    def kill_stale_processes(self):
        """Kill any running Neo4j Java processes that might interfere with startup"""
        try:
            log_message("Checking for stale Neo4j processes...")
            
            # Function to find and kill processes based on platform
            if platform.system().lower() == "darwin":  # macOS
                # First, check for the existence of any Neo4j Java processes
                try:
                    # Look for Java processes containing "neo4j"
                    check_cmd = ["pgrep", "-f", "neo4j"]
                    proc = subprocess.run(check_cmd, capture_output=True, text=True)
                    
                    if proc.stdout.strip():
                        log_message(f"Found {len(proc.stdout.strip().split())} potential Neo4j processes")
                        
                        # Get PIDs
                        pids = proc.stdout.strip().split()
                        for pid in pids:
                            try:
                                # Get more info about the process
                                ps_cmd = ["ps", "-p", pid, "-o", "command"]
                                proc_info = subprocess.run(ps_cmd, capture_output=True, text=True)
                                
                                # Only kill if it's definitely a Neo4j process
                                if "neo4j" in proc_info.stdout.lower():
                                    kill_cmd = ["kill", "-9", pid]
                                    subprocess.run(kill_cmd)
                                    log_message(f"Killed Neo4j process with PID {pid}")
                            except Exception as e:
                                log_message(f"Error processing PID {pid}: {str(e)}", True)
                    else:
                        log_message("No stale Neo4j processes found")
                        
                except Exception as e:
                    log_message(f"Error checking for Neo4j processes: {str(e)}", True)
                    
            elif platform.system().lower() == "windows":
                # For Windows, use taskkill to find and terminate Neo4j Java processes
                try:
                    # Find Java processes
                    check_cmd = ["tasklist", "/FI", "IMAGENAME eq java.exe", "/FO", "CSV"]
                    proc = subprocess.run(check_cmd, capture_output=True, text=True)
                    
                    # Check output for Neo4j related processes
                    if "java.exe" in proc.stdout:
                        log_message("Found Java processes, checking for Neo4j")
                        # Kill only the Neo4j related ones
                        kill_cmd = ["taskkill", "/F", "/FI", "IMAGENAME eq java.exe", "/FI", "WINDOWTITLE eq *neo4j*"]
                        subprocess.run(kill_cmd, capture_output=True)
                        log_message("Killed stale Neo4j Java processes")
                except Exception as e:
                    log_message(f"Error killing stale processes on Windows: {str(e)}", True)
            
            log_message("Process cleanup completed")
        except Exception as e:
            log_message(f"Error while killing stale processes: {str(e)}", True)

    def _fix_neo4j_startup_script(self):
        """Fix common issues in Neo4j startup scripts for macOS"""
        try:
            # Check if the startup script exists
            neo4j_script = os.path.join(self.server_dir, "bin", "neo4j")
            if not os.path.exists(neo4j_script):
                log_message("Neo4j startup script not found, skipping fix", True)
                return False
                
            log_message("Checking Neo4j startup script for issues...")
            
            # Read the script content
            with open(neo4j_script, 'r') as f:
                script_lines = f.readlines()
                
            # Find and fix syntax errors in the Darwin section
            fixed = False
            in_darwin_section = False
            darwin_section_start = -1
            darwin_section_end = -1
            
            # First pass: identify Darwin section
            for i, line in enumerate(script_lines):
                line = line.strip()
                if "Darwin*)" in line:
                    in_darwin_section = True
                    darwin_section_start = i
                elif in_darwin_section and line.endswith(";;"):
                    darwin_section_end = i
                    break
                    
            # Fix the Darwin section if found
            if darwin_section_start >= 0 and darwin_section_end >= 0:
                # Replace the Darwin section with a fixed version
                fixed_section = [
                    '  Darwin*) darwin=true\n',
                    '           if [ -z "$JAVA_VERSION" ] ; then\n',
                    '             JAVA_VERSION="CurrentJDK"\n',
                    '           else\n',
                    '             echo "Using Java version: $JAVA_VERSION"\n',
                    '           fi\n',
                    '           # Use the bundled JRE directly\n',
                    '           JAVA_HOME="' + os.path.join(APP_PATH, "jre", "Contents", "Home") + '"\n',
                    '           ;;\n'
                ]
                
                script_lines[darwin_section_start:darwin_section_end+1] = fixed_section
                fixed = True
                
                # Write the fixed script back
                with open(neo4j_script, 'w') as f:
                    f.writelines(script_lines)
                    
                # Make sure the script is executable
                os.chmod(neo4j_script, 0o755)
                log_message("Fixed Neo4j startup script")
                
            return fixed
        except Exception as e:
            log_message(f"Error fixing Neo4j startup script: {str(e)}", True)
            return False

    def set_initial_password(self, password="neo4j"):
        """Set the initial password for Neo4j before starting the server.
        Note: The default password is 'neo4j' and will be changed on first login."""
        try:
            if platform.system().lower() == "windows":
                cmd = [os.path.join(self.server_dir, "bin", "neo4j-admin.bat")]
            else:
                cmd = [os.path.join(self.server_dir, "bin", "neo4j-admin")]
            
            # Correct command syntax: neo4j-admin set-initial-password <password>
            cmd.extend(["set-initial-password", password])
            
            # Set NEO4J_HOME environment variable
            env = os.environ.copy()
            env["NEO4J_HOME"] = self.server_dir
            
            # Run the command
            result = subprocess.run(cmd, capture_output=True, text=True, env=env)
            if result.returncode == 0:
                log_message("Successfully set initial Neo4j password")
                return True
            else:
                log_message(f"Failed to set initial password: {result.stderr}", True)
                return False
        except Exception as e:
            log_message(f"Error setting initial password: {str(e)}", True)
            return False

# Dialog for managing document priorities
class DocumentPriorityDialog(wx.Dialog):
    def __init__(self, parent, documents, doc_priorities):
        super(DocumentPriorityDialog, self).__init__(parent, title="Document Priorities", size=(500, 400))
        
        self.documents = documents
        self.doc_priorities = doc_priorities.copy()
        
        # Create a panel and main sizer
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Add instructions
        instructions = wx.StaticText(panel, label="Set priority for each document:")
        main_sizer.Add(instructions, 0, wx.ALL, 10)
        
        # Create a scrolled panel for the documents
        self.scroll_panel = scrolled.ScrolledPanel(panel)
        self.scroll_panel.SetAutoLayout(True)
        self.scroll_panel.SetupScrolling()
        
        scroll_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Priority choices
        self.priority_levels = ["Low", "Medium", "High"]
        self.priority_controls = {}
        
        # Add controls for each document
        for doc in self.documents:
            doc_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            # Document name
            doc_label = wx.StaticText(self.scroll_panel, label=doc)
            doc_sizer.Add(doc_label, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
            
            # Priority dropdown
            priority_choice = wx.Choice(self.scroll_panel, choices=self.priority_levels)
            current_priority = self.doc_priorities.get(doc, "Medium")
            priority_choice.SetStringSelection(current_priority)
            doc_sizer.Add(priority_choice, 0)
            
            # Store the control reference
            self.priority_controls[doc] = priority_choice
            
            scroll_sizer.Add(doc_sizer, 0, wx.EXPAND | wx.ALL, 5)
        
        self.scroll_panel.SetSizer(scroll_sizer)
        main_sizer.Add(self.scroll_panel, 1, wx.EXPAND | wx.ALL, 10)
        
        # Add OK and Cancel buttons
        button_sizer = wx.StdDialogButtonSizer()
        ok_button = wx.Button(panel, wx.ID_OK)
        ok_button.SetDefault()
        button_sizer.AddButton(ok_button)
        cancel_button = wx.Button(panel, wx.ID_CANCEL)
        button_sizer.AddButton(cancel_button)
        button_sizer.Realize()
        
        main_sizer.Add(button_sizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        
        panel.SetSizer(main_sizer)
        self.Centre()
    
    def get_priorities(self):
        priorities = {}
        for doc, control in self.priority_controls.items():
            priorities[doc] = control.GetStringSelection()
        return priorities

# Dialog for saving/loading prompts
class PromptLibraryDialog(wx.Dialog):
    def __init__(self, parent, mode="load", current_prompt=""):
        title = "Load Prompt" if mode == "load" else "Save Prompt"
        super(PromptLibraryDialog, self).__init__(parent, title=title, size=(500, 400))
        
        self.mode = mode
        self.current_prompt = current_prompt
        self.prompts_dir = os.path.join(DATA_PATH, "Prompts")
        self.selected_prompt = None
        
        # Create a panel and main sizer
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Add appropriate controls based on mode
        if mode == "load":
            # Prompt list for loading
            list_label = wx.StaticText(panel, label="Select a prompt to load:")
            main_sizer.Add(list_label, 0, wx.ALL, 10)
            
            self.prompt_list = wx.ListBox(panel, style=wx.LB_SINGLE)
            self.load_saved_prompts()
            main_sizer.Add(self.prompt_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
            
            # Delete button for removing prompts
            delete_btn = wx.Button(panel, label="Delete Selected Prompt")
            delete_btn.Bind(wx.EVT_BUTTON, self.on_delete_prompt)
            main_sizer.Add(delete_btn, 0, wx.ALL, 10)
            
        else:  # Save mode
            # Prompt name field
            name_label = wx.StaticText(panel, label="Prompt Name:")
            main_sizer.Add(name_label, 0, wx.ALL, 10)
            
            self.name_field = wx.TextCtrl(panel)
            main_sizer.Add(self.name_field, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Preview of prompt to save
            preview_label = wx.StaticText(panel, label="Prompt Preview:")
            main_sizer.Add(preview_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
            
            preview_text = wx.TextCtrl(panel, value=current_prompt[:200] + ("..." if len(current_prompt) > 200 else ""), 
                                     style=wx.TE_MULTILINE | wx.TE_READONLY)
            preview_text.SetMinSize((400, 100))
            main_sizer.Add(preview_text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # Add OK and Cancel buttons
        button_sizer = wx.StdDialogButtonSizer()
        ok_button = wx.Button(panel, wx.ID_OK)
        ok_button.SetDefault()
        button_sizer.AddButton(ok_button)
        cancel_button = wx.Button(panel, wx.ID_CANCEL)
        button_sizer.AddButton(cancel_button)
        button_sizer.Realize()
        
        main_sizer.Add(button_sizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        
        panel.SetSizer(main_sizer)
        self.Centre()
    
    def load_saved_prompts(self):
        # Clear the list
        self.prompt_list.Clear()
        
        # Try to load from stable data path first
        if os.path.exists(self.prompts_dir):
            prompt_files = [f for f in os.listdir(self.prompts_dir) 
                           if os.path.isfile(os.path.join(self.prompts_dir, f)) 
                           and (f.lower().endswith('.json') or f.lower().endswith('.txt'))]
            
            # Add each file to the list (without extension)
            for prompt_file in prompt_files:
                prompt_name = os.path.splitext(prompt_file)[0]
                self.prompt_list.Append(prompt_name)
        else:
            # Try to load from legacy app directory for backward compatibility
            legacy_prompts_dir = os.path.join(APP_PATH, "Prompts")
            if os.path.exists(legacy_prompts_dir):
                log_message("Loading prompts from legacy app directory")
                prompt_files = [f for f in os.listdir(legacy_prompts_dir) 
                               if os.path.isfile(os.path.join(legacy_prompts_dir, f)) 
                               and (f.lower().endswith('.json') or f.lower().endswith('.txt'))]
                
                # Add each file to the list (without extension)
                for prompt_file in prompt_files:
                    prompt_name = os.path.splitext(prompt_file)[0]
                    self.prompt_list.Append(prompt_name)
    
    def on_delete_prompt(self, event):
        selected_idx = self.prompt_list.GetSelection()
        if selected_idx != wx.NOT_FOUND:
            prompt_name = self.prompt_list.GetString(selected_idx)
            
            # Confirm deletion
            dialog = wx.MessageDialog(self, 
                                     f"Are you sure you want to delete the prompt '{prompt_name}'?",
                                     "Confirm Deletion", 
                                     wx.YES_NO | wx.ICON_QUESTION)
            
            if dialog.ShowModal() == wx.ID_YES:
                # Create paths for both possible extensions (try stable path first, then legacy)
                json_path = os.path.join(self.prompts_dir, f"{prompt_name}.json") 
                txt_path = os.path.join(self.prompts_dir, f"{prompt_name}.txt")
                
                # If not found in stable path, try legacy app directory
                if not os.path.exists(json_path) and not os.path.exists(txt_path):
                    legacy_prompts_dir = os.path.join(APP_PATH, "Prompts")
                    json_path = os.path.join(legacy_prompts_dir, f"{prompt_name}.json")
                    txt_path = os.path.join(legacy_prompts_dir, f"{prompt_name}.txt")
                deleted = False
                
                # Try to delete JSON file if it exists
                if os.path.exists(json_path):
                    try:
                        os.remove(json_path)
                        deleted = True
                        log_message(f"Deleted JSON prompt: {prompt_name}")
                    except Exception as e:
                        log_message(f"Error deleting JSON prompt: {str(e)}", True)
                        
                # Try to delete TXT file if it exists
                if os.path.exists(txt_path):
                    try:
                        os.remove(txt_path)
                        deleted = True
                        log_message(f"Deleted TXT prompt: {prompt_name}")
                    except Exception as e:
                        log_message(f"Error deleting TXT prompt: {str(e)}", True)
                
                # Update the list if any file was deleted
                if deleted:
                    self.prompt_list.Delete(selected_idx)
                else:
                    wx.MessageBox(f"Error: Could not find or delete prompt files", "Error", wx.OK | wx.ICON_ERROR)
            
            dialog.Destroy()
    
    def get_prompt_content(self):
        if self.mode == "load":
            selected_idx = self.prompt_list.GetSelection()
            if selected_idx != wx.NOT_FOUND:
                prompt_name = self.prompt_list.GetString(selected_idx)
                self.selected_prompt = prompt_name
                
                # Try JSON format first from stable data path
                json_path = os.path.join(self.prompts_dir, f"{prompt_name}.json")
                txt_path = os.path.join(self.prompts_dir, f"{prompt_name}.txt")
                
                # If not found in stable path, try legacy app directory
                if not os.path.exists(json_path) and not os.path.exists(txt_path):
                    legacy_prompts_dir = os.path.join(APP_PATH, "Prompts")
                    json_path = os.path.join(legacy_prompts_dir, f"{prompt_name}.json")
                    txt_path = os.path.join(legacy_prompts_dir, f"{prompt_name}.txt")
                
                # Check if JSON file exists
                if os.path.exists(json_path):
                    try:
                        with open(json_path, 'r', encoding='utf-8') as f:
                            prompt_data = json.load(f)
                            return prompt_data.get("content", "")
                    except Exception as e:
                        log_message(f"Error loading JSON prompt: {str(e)}", True)
                        return ""
                
                # If JSON doesn't exist or failed, try TXT format
                elif os.path.exists(txt_path):
                    try:
                        with open(txt_path, 'r', encoding='utf-8') as f:
                            return f.read()
                    except Exception as e:
                        log_message(f"Error loading TXT prompt: {str(e)}", True)
                        return ""
                        
                return ""
            return ""
        else:
            return self.current_prompt
    
    def get_prompt_name(self):
        if self.mode == "load":
            return self.selected_prompt
        else:
            return self.name_field.GetValue()

class MessageEditDialog(wx.Dialog):
    def __init__(self, parent, message, title="Edit Message"):
        super(MessageEditDialog, self).__init__(
            parent, title=title, size=(700, 500)
        )
        
        # Create main sizer
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Message text control
        self.message_ctrl = wx.TextCtrl(
            self, style=wx.TE_MULTILINE | wx.TE_RICH2
        )
        self.message_ctrl.SetValue(message)
        main_sizer.Add(self.message_ctrl, 1, wx.EXPAND | wx.ALL, 10)
        
        # Buttons
        button_sizer = wx.StdDialogButtonSizer()
        
        self.save_button = wx.Button(self, wx.ID_OK, "Save")
        self.save_button.Bind(wx.EVT_BUTTON, self.on_save)
        button_sizer.AddButton(self.save_button)
        
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, "Cancel")
        button_sizer.AddButton(self.cancel_button)
        
        button_sizer.Realize()
        main_sizer.Add(button_sizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        
        self.SetSizer(main_sizer)
        
    def on_save(self, event):
        self.EndModal(wx.ID_OK)
        
    def GetMessage(self):
        return self.message_ctrl.GetValue()

# Settings Dialog for API Keys
class SettingsDialog(wx.Dialog):
    def __init__(self, parent, config):
        super(SettingsDialog, self).__init__(
            parent, title="Settings", size=(500, 600),  # Increased height for new section
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER
        )
        
        self.config = config
        self.api_keys = {}
        self.api_endpoints = {}  # New dict to store endpoints
        
        # Load existing API keys and endpoints from environment
        for model_key, model_config in self.config.get("models", {}).items():
            api_key_env = model_config.get("api_key_env", "")
            api_base_env = model_config.get("api_base_env", "")  # Get endpoint env var name
            if api_key_env:
                self.api_keys[model_key] = os.environ.get(api_key_env, "")
            if api_base_env:
                self.api_endpoints[model_key] = os.environ.get(api_base_env, "")
        
        # Create main panel and sizer
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Create notebook for tabbed interface
        notebook = wx.Notebook(panel)
        
        # API Keys tab
        api_keys_panel = wx.Panel(notebook)
        api_keys_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Title
        title_text = wx.StaticText(api_keys_panel, label="API Key Configuration")
        font = title_text.GetFont()
        font.SetPointSize(12)
        font.SetWeight(wx.FONTWEIGHT_BOLD)
        title_text.SetFont(font)
        api_keys_sizer.Add(title_text, 0, wx.ALL, 10)
        
        # Description
        description = wx.StaticText(api_keys_panel, label="Enter your API keys and endpoints for the following models:")
        api_keys_sizer.Add(description, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # Create a scrolled window for API key inputs
        scroll_window = wx.ScrolledWindow(api_keys_panel, style=wx.VSCROLL)
        scroll_window.SetScrollRate(0, 10)
        scroll_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Add API key input fields
        self.api_key_ctrls = {}
        self.api_endpoint_ctrls = {}  # New dict to store endpoint controls
        
        for model_key, model_config in sorted(self.config.get("models", {}).items()):
            if "api_key_env" in model_config:
                # Create a panel for this model
                model_panel = wx.Panel(scroll_window)
                model_sizer = wx.BoxSizer(wx.VERTICAL)
                
                # Model name label
                model_name = model_config.get("name", model_key)
                label = wx.StaticText(model_panel, label=f"{model_name} Configuration:")
                model_sizer.Add(label, 0, wx.BOTTOM, 5)
                
                # API key input field
                key_label = wx.StaticText(model_panel, label="API Key:")
                model_sizer.Add(key_label, 0, wx.BOTTOM, 5)
                
                api_key_ctrl = wx.TextCtrl(model_panel, style=wx.TE_PASSWORD)
                if model_key in self.api_keys:
                    api_key_ctrl.SetValue(self.api_keys[model_key])
                model_sizer.Add(api_key_ctrl, 0, wx.EXPAND | wx.BOTTOM, 10)
                
                # Environment variable name for API key
                env_name = model_config.get("api_key_env", "")
                env_label = wx.StaticText(model_panel, label=f"Environment Variable: {env_name}")
                font = env_label.GetFont()
                font.SetPointSize(8)
                env_label.SetFont(font)
                model_sizer.Add(env_label, 0, wx.BOTTOM, 15)
                
                # Add endpoint input for Azure
                if model_key == "azure":
                    endpoint_label = wx.StaticText(model_panel, label="API Endpoint:")
                    model_sizer.Add(endpoint_label, 0, wx.BOTTOM, 5)
                    
                    endpoint_ctrl = wx.TextCtrl(model_panel)
                    if model_key in self.api_endpoints:
                        endpoint_ctrl.SetValue(self.api_endpoints[model_key])
                    endpoint_ctrl.SetHint("https://your-resource-name.openai.azure.com/")
                    model_sizer.Add(endpoint_ctrl, 0, wx.EXPAND | wx.BOTTOM, 10)
                    

                       # Model Name
                    model_name_label = wx.StaticText(model_panel, label="Model Name:")
                    model_sizer.Add(model_name_label, 0, wx.BOTTOM, 5)
                    self.azure_model_name_ctrl = wx.TextCtrl(model_panel)
                    self.azure_model_name_ctrl.SetValue(model_config.get("model_name", ""))
                    model_sizer.Add(self.azure_model_name_ctrl, 0, wx.EXPAND | wx.BOTTOM, 10)

   # Deployment Name
                    deployment_name_label = wx.StaticText(model_panel, label="Deployment Name:")
                    model_sizer.Add(deployment_name_label, 0, wx.BOTTOM, 5)
                    self.azure_deployment_name_ctrl = wx.TextCtrl(model_panel)
                    self.azure_deployment_name_ctrl.SetValue(model_config.get("deployment_name", ""))
                    model_sizer.Add(self.azure_deployment_name_ctrl, 0, wx.EXPAND | wx.BOTTOM, 10)

   # Embedding Deployment
                    embedding_deployment_label = wx.StaticText(model_panel, label="Embedding Deployment:")
                    model_sizer.Add(embedding_deployment_label, 0, wx.BOTTOM, 5)
                    self.azure_embedding_deployment_ctrl = wx.TextCtrl(model_panel)
                    self.azure_embedding_deployment_ctrl.SetValue(model_config.get("embedding_deployment", ""))
                    model_sizer.Add(self.azure_embedding_deployment_ctrl, 0, wx.EXPAND | wx.BOTTOM, 10)
                    # Environment variable name for endpoint
                    endpoint_env_name = model_config.get("api_base_env", "")
                    endpoint_env_label = wx.StaticText(model_panel, label=f"Environment Variable: {endpoint_env_name}")
                    endpoint_env_label.SetFont(font)  # Reuse the small font
                    model_sizer.Add(endpoint_env_label, 0, wx.BOTTOM, 15)

                    # API Version
                    api_version_label = wx.StaticText(model_panel, label="API Version:")
                    model_sizer.Add(api_version_label, 0, wx.BOTTOM, 5)
                    self.azure_api_version_ctrl = wx.TextCtrl(model_panel)
                    self.azure_api_version_ctrl.SetValue(model_config.get("api_version", ""))
                    model_sizer.Add(self.azure_api_version_ctrl, 0, wx.EXPAND | wx.BOTTOM, 10)
                    
                    # Store reference to the endpoint control
                    self.api_endpoint_ctrls[model_key] = endpoint_ctrl
                
                model_panel.SetSizer(model_sizer)
                scroll_sizer.Add(model_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
                
                # Store reference to the control
                self.api_key_ctrls[model_key] = api_key_ctrl
        
        scroll_window.SetSizer(scroll_sizer)
        api_keys_sizer.Add(scroll_window, 1, wx.EXPAND | wx.ALL, 10)
        api_keys_panel.SetSizer(api_keys_sizer)
        
        # System Prompt tab
        prompt_panel = wx.Panel(notebook)
        prompt_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Title
        prompt_title = wx.StaticText(prompt_panel, label="System Prompt Configuration")
        prompt_title.SetFont(font)
        prompt_sizer.Add(prompt_title, 0, wx.ALL, 10)
        
        # Description
        prompt_desc = wx.StaticText(prompt_panel, 
            label="Configure the system prompt used for all interactions.\nThe RAG prompt will automatically be updated with the same base prompt.")
        prompt_sizer.Add(prompt_desc, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # System prompt input
        self.system_prompt_ctrl = wx.TextCtrl(prompt_panel, style=wx.TE_MULTILINE | wx.TE_WORDWRAP)
        self.system_prompt_ctrl.SetMinSize((-1, 150))  # Set minimum height
        self.system_prompt_ctrl.SetValue(self.config.get("system_prompt", 
            "You are a helpful AI research assistant. Your goal is to help researchers write new papers or expand work-in-progress papers based on the provided documents and instructions."))
        prompt_sizer.Add(self.system_prompt_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # Preview of RAG prompt
        rag_label = wx.StaticText(prompt_panel, label="Preview of RAG Prompt (automatically updated):")
        prompt_sizer.Add(rag_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        
        self.rag_preview = wx.TextCtrl(prompt_panel, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.rag_preview.SetMinSize((-1, 100))
        prompt_sizer.Add(self.rag_preview, 1, wx.EXPAND | wx.ALL, 10)
        
        # Bind system prompt changes to update RAG preview
        self.system_prompt_ctrl.Bind(wx.EVT_TEXT, self.on_system_prompt_change)
        
        prompt_panel.SetSizer(prompt_sizer)
        
        # Add pages to notebook
        notebook.AddPage(api_keys_panel, "API Keys")
        notebook.AddPage(prompt_panel, "System Prompt")
        
        main_sizer.Add(notebook, 1, wx.EXPAND | wx.ALL, 10)
        
        # Buttons
        button_sizer = wx.StdDialogButtonSizer()
        
        self.save_button = wx.Button(panel, wx.ID_OK, "Save Settings")
        self.save_button.Bind(wx.EVT_BUTTON, self.on_save)
        button_sizer.AddButton(self.save_button)
        
        self.cancel_button = wx.Button(panel, wx.ID_CANCEL, "Cancel")
        button_sizer.AddButton(self.cancel_button)
        
        button_sizer.Realize()
        main_sizer.Add(button_sizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        
        panel.SetSizer(main_sizer)
        
        # Set minimum size
        self.SetMinSize(wx.Size(400, 400))
        
        # Initial RAG preview update
        self.on_system_prompt_change(None)
    
    def on_system_prompt_change(self, event):
        """Update the RAG preview when system prompt changes"""
        system_prompt = self.system_prompt_ctrl.GetValue()
        rag_suffix = "\nBelow are some relevant passages from documents that might help answer the user's question.\nThe documents are connected in a knowledge graph, which provides additional context about the relationships."
        self.rag_preview.SetValue(system_prompt + rag_suffix)
    
    def on_save(self, event):
        # Save API keys and endpoints to environment variables
        for model_key, api_key_ctrl in self.api_key_ctrls.items():
            api_key = api_key_ctrl.GetValue().strip()
            if model_key in self.config.get("models", {}):
                api_key_env = self.config["models"][model_key].get("api_key_env", "")
                if api_key_env and api_key:
                    os.environ[api_key_env] = api_key
                    log_message(f"Updated API key for {model_key}")
                    
                # Save endpoint for Azure
                if model_key == "azure" and model_key in self.api_endpoint_ctrls:
                    endpoint = self.api_endpoint_ctrls[model_key].GetValue().strip()
                    api_base_env = self.config["models"][model_key].get("api_base_env", "")
                    if api_base_env and endpoint:
                        os.environ[api_base_env] = endpoint
                        log_message(f"Updated API endpoint for {model_key}")


                           # Save Azure model settings
                    if (
                        self.azure_model_name_ctrl
                        and self.azure_deployment_name_ctrl
                        and self.azure_embedding_deployment_ctrl
                        and self.azure_api_version_ctrl
                    ):
                        azure_config = self.config["models"].get("azure", {})
                        azure_config["model_name"] = self.azure_model_name_ctrl.GetValue().strip()
                        azure_config["deployment_name"] = self.azure_deployment_name_ctrl.GetValue().strip()
                        azure_config["embedding_deployment"] = self.azure_embedding_deployment_ctrl.GetValue().strip()
                        azure_config["api_version"] = self.azure_api_version_ctrl.GetValue().strip()
                        self.config["models"]["azure"] = azure_config
        
        # Save system prompt to config
        system_prompt = self.system_prompt_ctrl.GetValue().strip()
        if system_prompt:
            self.config["system_prompt"] = system_prompt
            # Save config to file
            config_path = os.path.join(APP_PATH, "config.json")
            try:
                with open(config_path, 'w') as f:
                    json.dump(self.config, indent=2, fp=f)
                log_message("System prompt saved to config")
            except Exception as e:
                log_message(f"Error saving config: {str(e)}", True)
        
        # Create a .env file to store the API keys and endpoints persistently
        try:
            env_path = os.path.join(APP_PATH, ".env")
            with open(env_path, 'w') as f:
                for model_key, api_key_ctrl in self.api_key_ctrls.items():
                    api_key = api_key_ctrl.GetValue().strip()
                    if model_key in self.config.get("models", {}):
                        api_key_env = self.config["models"][model_key].get("api_key_env", "")
                        if api_key_env and api_key:
                            f.write(f"{api_key_env}={api_key}\n")
                        
                        # Save endpoint for Azure
                        if model_key == "azure" and model_key in self.api_endpoint_ctrls:
                            endpoint = self.api_endpoint_ctrls[model_key].GetValue().strip()
                            api_base_env = self.config["models"][model_key].get("api_base_env", "")
                            if api_base_env and endpoint:
                                f.write(f"{api_base_env}={endpoint}\n")
            
            log_message("API keys and endpoints saved to .env file")
        except Exception as e:
            log_message(f"Error saving API keys and endpoints to .env file: {str(e)}", True)
        
        self.EndModal(wx.ID_OK)


class ResearchAssistantApp(wx.Frame):
    def __init__(self):
        super(ResearchAssistantApp, self).__init__(
            None, title="RAG Assistant Bot", 
            size=(1200, 800)
        )
        
        # Initialize application state
        self.conversation_history = []
        self.documents = {}  # Filename -> Content
        self.document_priorities = {}  # Filename -> Priority (High, Medium, Low)
        self.document_selections = {}  # Filename -> Boolean (checkbox state)
        self.xlsx_metadata = {}  # Filename -> List of row metadata for XLSX files
        self.message_positions = []
        self.db_initialized = False
        self.neo4j_manager = None
        self.neo4j_server = None
        self.rag_chain = None
        
        # Token mode management
        self.token_mode = DEFAULT_TOKEN_MODE
        
        # Multiple database pair management
        self.database_pairs = {}  # pair_name -> {neo4j_manager, neo4j_server, documents, document_priorities}
        self.current_pair_name = "default"
        self.db_name = f"pair_{self.current_pair_name}"
        self.database_pairs_config_file = os.path.join(DATA_PATH, "database_pairs_config.json")
        
        # Initialize streaming state
        self.current_streaming_response = None
        
        # Create and bind custom event types
        global StreamEvent
        StreamEvent, EVT_STREAM = wx.lib.newevent.NewEvent()
        self.Bind(EVT_STREAM, self.on_stream_event)
        
        # Create and bind custom database initialized event
        global DbInitEvent
        DbInitEvent, EVT_DB_INIT = wx.lib.newevent.NewEvent()
        self.Bind(EVT_DB_INIT, self.on_db_init_event)
        
        # Application path
        self.base_path = APP_PATH
        
        # Load configuration
        self.config = load_config() or create_default_config()
        
        # Initialize member variables
        self.conversation_dirty = False
        self.showing_loader = False
        
        # Load database pairs configuration
        self.load_database_pairs_config()
        # Ensure db_name is updated after loading config
        self.db_name = f"pair_{self.current_pair_name}"
        
        # Load document info for current database pair
        self.load_document_info()
        
        # Setup UI
        self.setup_ui()
        
        # Center the window on the screen
        self.Centre()
        
        # Initialize the database in a background thread
        threading.Thread(target=self.initialize_database, daemon=True).start()
        
        # Register event handler for database initialization
        self.Bind(EVT_DB_INIT, self.on_db_init_event)
        self.Bind(EVT_STREAM, self.on_stream_event)
        
        # Register close handler
        self.Bind(wx.EVT_CLOSE, self.on_close)
        
        # Show the window
        self.Show()
        
        # Initialize status bar with token mode
        token_profile = self.get_current_token_profile()
        self.SetStatusText(f"Token Mode: {self.token_mode} (Input: {token_profile['input_budget']:,}, Output: {token_profile['output_budget']:,})")
    
    def load_database_pairs_config(self):
        """Load database pairs configuration from disk"""
        try:
            # Try to load from stable data path first
            if os.path.exists(self.database_pairs_config_file):
                with open(self.database_pairs_config_file, 'r') as f:
                    config = json.load(f)
                    self.database_pairs = config.get("database_pairs", {})
                    self.current_pair_name = config.get("current_pair_name", "default")
                log_message(f"Loaded {len(self.database_pairs)} database pairs configuration from stable data path")
            else:
                # Try to load from legacy app directory for backward compatibility
                legacy_config_file = os.path.join(APP_PATH, "database_pairs_config.json")
                if os.path.exists(legacy_config_file):
                    log_message("Loading database pairs configuration from legacy app directory")
                    with open(legacy_config_file, 'r') as f:
                        config = json.load(f)
                        self.database_pairs = config.get("database_pairs", {})
                        self.current_pair_name = config.get("current_pair_name", "default")
                    log_message(f"Loaded {len(self.database_pairs)} database pairs configuration from legacy location")
                    # Save to new location for future use
                    self.save_database_pairs_config()
                else:
                    # Initialize with default pair
                    self.database_pairs = {"default": {"created": time.time(), "description": "Default database pair"}}
                    self.current_pair_name = "default"
                    self.save_database_pairs_config()
        except Exception as e:
            log_message(f"Error loading database pairs config: {str(e)}", True)
            # Initialize with default pair on error
            self.database_pairs = {"default": {"created": time.time(), "description": "Default database pair"}}
            self.current_pair_name = "default"
    
    def save_database_pairs_config(self):
        """Save database pairs configuration to disk"""
        try:
            config = {
                "database_pairs": self.database_pairs,
                "current_pair_name": self.current_pair_name
            }
            with open(self.database_pairs_config_file, 'w') as f:
                json.dump(config, f, indent=2)
            log_message("Database pairs configuration saved")
        except Exception as e:
            log_message(f"Error saving database pairs config: {str(e)}", True)
    
    def get_current_pair_data(self):
        """Get the current database pair's data"""
        if self.current_pair_name not in self.database_pairs:
            # Create default pair if it doesn't exist
            self.database_pairs[self.current_pair_name] = {
                "created": time.time(),
                "description": f"Database pair: {self.current_pair_name}",
                "documents": {},
                "document_priorities": {},
                "document_selections": {},
                "xlsx_metadata": {}
            }
        return self.database_pairs[self.current_pair_name]
    
    def save_current_pair_data(self):
        """Save the current database pair's data"""
        current_pair = self.get_current_pair_data()
        current_pair["documents"] = self.documents
        current_pair["document_priorities"] = self.document_priorities
        current_pair["document_selections"] = self.document_selections
        current_pair["xlsx_metadata"] = self.xlsx_metadata
        self.save_database_pairs_config()
    
    def switch_database_pair(self, pair_name):
        """Switch to a different database pair"""
        if pair_name == self.current_pair_name:
            return
        
        try:
            log_message(f"Switching from '{self.current_pair_name}' to '{pair_name}' database pair")
            
            # Save current pair data
            self.save_current_pair_data()
            
            # Close current database connections
            if self.neo4j_manager:
                try:
                    self.neo4j_manager.close()
                except:
                    pass
                self.neo4j_manager = None
            
            if self.neo4j_server:
                try:
                    self.neo4j_server.stop()
                except:
                    pass
                self.neo4j_server = None
            
            # Switch to new pair
            self.current_pair_name = pair_name
            # Update db_name for the new pair
            self.db_name = f"pair_{self.current_pair_name}"
            
            # Load new pair data
            current_pair = self.get_current_pair_data()
            self.documents = current_pair.get("documents", {})
            self.document_priorities = current_pair.get("document_priorities", {})
            self.document_selections = current_pair.get("document_selections", {})
            self.xlsx_metadata = current_pair.get("xlsx_metadata", {})
            
            # Reset database state
            self.db_initialized = False
            self.rag_chain = None
            
            # Update UI
            self.refresh_document_list()
            if hasattr(self, 'db_status'):
                self.db_status.SetLabel(f"Database: {pair_name} - Initializing...")
            
            # Initialize new database pair
            threading.Thread(target=self.initialize_database, daemon=True).start()
            
            # Clear chat history for new context
            self.conversation_history = []
            if hasattr(self, 'chat_display'):
                self.chat_display.SetValue("")
            
            log_message(f"Successfully switched to '{pair_name}' database pair")
            
        except Exception as e:
            log_message(f"Error switching database pair: {str(e)}", True)
            wx.MessageBox(f"Error switching database pair: {str(e)}", "Error", wx.OK | wx.ICON_ERROR)
    
    def create_database_pair(self, pair_name, description=""):
        """Create a new database pair"""
        try:
            if pair_name in self.database_pairs:
                raise ValueError(f"Database pair '{pair_name}' already exists")
            
            # Create new pair configuration
            self.database_pairs[pair_name] = {
                "created": time.time(),
                "description": description or f"Database pair: {pair_name}",
                "documents": {},
                "document_priorities": {},
                "document_selections": {},
                "xlsx_metadata": {}
            }
            
            self.save_database_pairs_config()
            log_message(f"Created new database pair: '{pair_name}'")
            return True
            
        except Exception as e:
            log_message(f"Error creating database pair: {str(e)}", True)
            return False
    
    def delete_database_pair(self, pair_name):
        """Delete a database pair"""
        try:
            if pair_name == "default":
                raise ValueError("Cannot delete the default database pair")
            
            if pair_name not in self.database_pairs:
                raise ValueError(f"Database pair '{pair_name}' does not exist")
            
            # If we're deleting the current pair, switch to default first
            if pair_name == self.current_pair_name:
                self.switch_database_pair("default")
            
            # Remove the pair
            del self.database_pairs[pair_name]
            self.save_database_pairs_config()
            
            log_message(f"Deleted database pair: '{pair_name}'")
            return True
            
        except Exception as e:
            log_message(f"Error deleting database pair: {str(e)}", True)
            return False
    
    def save_document_info(self):
        """Save document list and priorities to disk for current database pair"""
        try:
            # Save to current database pair data
            self.save_current_pair_data()
            
            # Also save to legacy format for backward compatibility
            # Create Documents directory if it doesn't exist
            documents_dir = DOCS_DIR
            os.makedirs(documents_dir, exist_ok=True)
            
            # Get list of filenames
            filenames = list(self.documents.keys())
            
            # Create document info to save
            document_info = {
                "filenames": filenames,
                "priorities": self.document_priorities,
                "selections": self.document_selections,
                "xlsx_metadata": self.xlsx_metadata
            }
            
            # Save to JSON file in stable data path
            info_path = os.path.join(DATA_PATH, "document_info.json")
            with open(info_path, 'w') as f:
                json.dump(document_info, f, indent=2)
            
            log_message(f"Document info saved for database pair: {self.current_pair_name}")
        except Exception as e:
            log_message(f"Error saving document info: {str(e)}", True)
    
    def load_document_info(self):
        """Load document list and priorities from disk for current database pair"""
        try:
            # Load from current database pair data
            current_pair = self.get_current_pair_data()
            self.documents = current_pair.get("documents", {})
            self.document_priorities = current_pair.get("document_priorities", {})
            self.document_selections = current_pair.get("document_selections", {})
            self.xlsx_metadata = current_pair.get("xlsx_metadata", {})
            
            # If no documents in current pair, try to load from legacy format
            if not self.documents:
                # Check if document info file exists in stable data path first
                info_path = os.path.join(DATA_PATH, "document_info.json")
                if os.path.exists(info_path):
                    log_message("Loading documents from stable data path")
                else:
                    # Fallback to app directory for backward compatibility
                    info_path = os.path.join(self.base_path, "document_info.json")
                    if os.path.exists(info_path):
                        log_message("Loading documents from legacy app directory format")
                if os.path.exists(info_path):
                    log_message("Loading documents from legacy format for backward compatibility")
                    
                    # Load document info
                    with open(info_path, 'r') as f:
                        document_info = json.load(f)
                    
                    # Get list of filenames and priorities
                    filenames = document_info.get("filenames", [])
                    self.document_priorities = document_info.get("priorities", {})
                    self.document_selections = document_info.get("selections", {})
                    self.xlsx_metadata = document_info.get("xlsx_metadata", {})
                    
                    # Load each document from file
                    documents_dir = DOCS_DIR
                    for filename in filenames:
                        file_path = os.path.join(documents_dir, filename)
                        
                        # Check if file exists
                        if not os.path.exists(file_path):
                            log_message(f"Warning: Document '{filename}' not found in Documents directory", True)
                            continue
                        
                        # Load document content based on file extension
                        file_extension = os.path.splitext(filename)[1].lower()
                        content = ""
                        
                        try:
                            # Use appropriate method to read file based on extension
                            if file_extension == '.pdf':
                                try:
                                    import pypdf
                                    with open(file_path, 'rb') as f:
                                        pdf_reader = pypdf.PdfReader(f)
                                        for page in pdf_reader.pages:
                                            content += page.extract_text() + "\n"
                                except ImportError:
                                    content = f"[PDF content not extracted - required modules not available]\n\nFile: {filename}"
                            elif file_extension == '.docx':
                                try:
                                    import docx
                                    doc = docx.Document(file_path)
                                    for para in doc.paragraphs:
                                        content += para.text + "\n"
                                    log_message(f"Successfully extracted content from DOCX: {filename}")
                                except ImportError:
                                    content = f"[DOCX content not extracted - docx module not available]\n\nFile: {filename}"
                                    log_message(f"Warning: python-docx module not available for {filename}", True)
                                except Exception as e:
                                    content = f"[DOCX content not extracted - error: {str(e)}]\n\nFile: {filename}"
                                    log_message(f"Error extracting DOCX content from {filename}: {str(e)}", True)
                            elif file_extension == '.xlsx':
                                try:
                                    import openpyxl
                                    # XLSX processing with row integrity preservation and metadata
                                    content = f"Excel File: {filename}\n\n"
                                    
                                    # Store XLSX metadata for each row
                                    xlsx_metadata = []
                                    
                                    # Log memory before processing
                                    log_memory_usage(f"Before processing {filename}")
                                    
                                    # Load workbook
                                    workbook = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
                                    sheet_names = workbook.sheetnames
                                    
                                    log_message(f"Processing XLSX file: {filename} with {len(sheet_names)} sheets")
                                    
                                    for sheet_name in sheet_names:
                                        try:
                                            content += f"=== Sheet: {sheet_name} ===\n"
                                            
                                            # Get the worksheet
                                            worksheet = workbook[sheet_name]
                                            
                                            # Process rows with integrity preservation
                                            max_rows_to_process = 10000  # Limit total rows to prevent memory issues
                                            rows_processed = 0
                                            
                                            # Get header row first
                                            header_row = []
                                            for cell in worksheet[1]:
                                                header_row.append(str(cell.value) if cell.value is not None else "")
                                            
                                            # Add header to content
                                            if any(header_row):
                                                content += "Header: " + " | ".join(header_row) + "\n"
                                                content += "-" * (len(" | ".join(header_row)) + 8) + "\n"
                                            
                                            # Process data rows
                                            for row_idx, row in enumerate(worksheet.iter_rows(min_row=2, values_only=True), start=2):
                                                if rows_processed >= max_rows_to_process:
                                                    content += f"\n[Note: Showing first {max_rows_to_process} rows due to memory constraints]\n"
                                                    break
                                                
                                                # Convert row to string while preserving row integrity
                                                row_values = []
                                                for cell_value in row:
                                                    if cell_value is not None:
                                                        # Handle different data types appropriately
                                                        if isinstance(cell_value, (int, float)):
                                                            row_values.append(str(cell_value))
                                                        elif isinstance(cell_value, str):
                                                            row_values.append(cell_value)
                                                        else:
                                                            row_values.append(str(cell_value))
                                                    else:
                                                        row_values.append("")
                                                
                                                # Join row values with separator to maintain row integrity
                                                row_content = " | ".join(row_values)
                                                if row_content.strip():  # Only add non-empty rows
                                                    content += f"Row {row_idx}: {row_content}\n"
                                                    
                                                    # Store metadata for this row
                                                    row_metadata = {
                                                        "source_file": file_path,
                                                        "sheet_name": sheet_name,
                                                        "row_number": row_idx,
                                                        "column_values": row_values.copy(),  # Store original cell values
                                                        "header_row": header_row.copy() if header_row else []
                                                    }
                                                    xlsx_metadata.append(row_metadata)
                                                    
                                                    rows_processed += 1
                                            
                                            content += f"\n[Sheet '{sheet_name}' processed - {rows_processed} data rows shown]\n\n"
                                            
                                        except Exception as sheet_error:
                                            log_message(f"Error processing sheet '{sheet_name}': {str(sheet_error)}", True)
                                            content += f"[Error processing sheet '{sheet_name}']\n\n"
                                    
                                    # Close workbook to free memory
                                    workbook.close()
                                    
                                    # Store XLSX metadata for later use
                                    self.xlsx_metadata[filename] = xlsx_metadata
                                    
                                    # Final garbage collection and memory check
                                    force_garbage_collection()
                                    log_memory_usage(f"After processing {filename}")
                                    
                                    log_message(f"Successfully extracted content from XLSX: {filename} with {len(xlsx_metadata)} rows of metadata")
                                    
                                except ImportError:
                                    content = f"[XLSX content not extracted - openpyxl module not available]\n\nFile: {filename}"
                                    log_message(f"Warning: openpyxl module not available for {filename}", True)
                                except Exception as e:
                                    content = f"[XLSX content not extracted - error: {str(e)}]\n\nFile: {filename}"
                                    log_message(f"Error extracting XLSX content from {filename}: {str(e)}", True)
                            else:
                                # Plain text or markdown
                                try:
                                    with open(file_path, 'r', encoding='utf-8') as f:
                                        content = f.read()
                                except UnicodeDecodeError:
                                    # Try another encoding if UTF-8 fails
                                    try:
                                        with open(file_path, 'r', encoding='latin-1') as f:
                                            content = f.read()
                                    except Exception as e:
                                        content = f"[Error reading file: {str(e)}]\n\nFile: {filename}"
                            
                            # Store document content
                            self.documents[filename] = content
                        except Exception as e:
                            log_message(f"Error loading document '{filename}': {str(e)}", True)
                    
                    # Save to current pair data
                    self.save_current_pair_data()
            
            log_message(f"Loaded {len(self.documents)} documents for database pair: {self.current_pair_name}")
            
        except Exception as e:
            log_message(f"Error loading document info: {str(e)}", True)
    
    def initialize_database(self):
        """Initialize the Neo4j database connection"""
        try:
            # First check if Neo4j is available
            if not NEO4J_AVAILABLE:
                log_message("Neo4j functionality is not available", True)
                # Post event to main thread
                wx.PostEvent(self, DbInitEvent(success=False, error="Neo4j functionality is not available"))
                return
            
            # Set up Neo4j environment
            app_dir = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
            neo4j_dir = DB_ROOT  # Use stable data path for Neo4j database
            jre_dir = os.path.join(app_dir, 'jre')  # Keep JRE in app directory
            
            # Set environment variables
            os.environ['NEO4J_DB_PATH'] = neo4j_dir
            os.environ['NEO4J_DATA_PATH'] = os.path.join(neo4j_dir, 'data')
            os.environ['NEO4J_LOGS_PATH'] = os.path.join(neo4j_dir, 'logs')
            os.environ['NEO4J_CONF_PATH'] = os.path.join(neo4j_dir, 'conf')
            os.environ['JAVA_HOME'] = jre_dir
            os.environ['JRE_HOME'] = jre_dir
            
            # Create necessary directories
            os.makedirs(os.path.join(neo4j_dir, 'data'), exist_ok=True)
            os.makedirs(os.path.join(neo4j_dir, 'logs'), exist_ok=True)
            os.makedirs(os.path.join(neo4j_dir, 'conf'), exist_ok=True)
            os.makedirs(os.path.join(neo4j_dir, 'neo4j-server', 'conf'), exist_ok=True)
            
            # Copy Neo4j configuration if needed
            conf_template = os.path.join(neo4j_dir, 'conf', 'neo4j.conf.template')
            conf_target = os.path.join(neo4j_dir, 'neo4j-server', 'conf', 'neo4j.conf')
            if os.path.exists(conf_template):
                log_message("Updating Neo4j configuration from template...")
                shutil.copy2(conf_template, conf_target)
                log_message("Neo4j configuration updated from template")
                
            # Initialize the embedded Neo4j server
            self.neo4j_server = EmbeddedNeo4jServer()
            
            # Check JRE if it's bundled
            jre_status = self.neo4j_server.check_bundled_jre()
            if jre_status:
                log_message("Found bundled JRE - will use for Neo4j")
            else:
                log_message("No bundled JRE found - will use system Java if available")
            
            # Start the server in a separate thread
            log_message("Starting Neo4j server...")
            server_thread = threading.Thread(target=self._start_neo4j_server_with_retry)
            server_thread.daemon = True
            server_thread.start()
        except Exception as e:
            log_message(f"Error initializing database: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            # Post event to main thread
            wx.PostEvent(self, DbInitEvent(success=False, error=str(e)))
            
    def _start_neo4j_server_with_retry(self):
        """Start Neo4j server with retry logic"""
        max_retries = 3
        
        # Set timeout for Neo4j startup
        self.neo4j_startup_timed_out = False
        
        # Create timeout event
        def timeout_handler():
            log_message("Neo4j server startup timed out", True)
            self.neo4j_startup_timed_out = True
            
            # Post event to main thread
            if hasattr(self, 'db_init_complete_callback') and self.db_init_complete_callback:
                wx.PostEvent(self, DbInitEvent(success=False, error="Neo4j server startup timed out"))
        
        # Start timeout timer (increased from 120 to 300 seconds for slower systems)
        timeout = threading.Timer(300, timeout_handler)
        timeout.daemon = True
        timeout.start()
        
        try:
            # Check if we should preserve Neo4j data
            preserve_data = os.environ.get('PRESERVE_NEO4J_DATA', 'True').lower() == 'true'
            
            # Check for a preservation marker file
            preserve_marker = os.path.join(DB_ROOT, ".preserve")
            if os.path.exists(preserve_marker):
                preserve_data = True
                log_message("Neo4j data preservation marker file found")
                
            for attempt in range(max_retries):
                # Check if timeout occurred
                if self.neo4j_startup_timed_out:
                    log_message("Aborting Neo4j startup due to timeout", True)
                    return
                
                # For first attempt, do a complete reset only if not preserving data
                if attempt == 0 and not preserve_data:
                    log_message("Performing complete Neo4j server reset for version upgrade...")
                    self.neo4j_server.stop()
                    
                    # Remove existing Neo4j installation
                    if os.path.exists(self.neo4j_server.server_dir):
                        try:
                            shutil.rmtree(self.neo4j_server.server_dir)
                            log_message("Removed existing Neo4j installation")
                        except Exception as e:
                            log_message(f"Error removing Neo4j directory: {str(e)}", True)
                            
                    # Clean up any database files
                    self.neo4j_server.cleanup_database_files()
                elif attempt == 0 and preserve_data:
                    log_message("Neo4j data preservation is enabled, skipping server reset...")
                    # Just ensure the server is stopped
                    self.neo4j_server.stop()
                    # Only clean up lock files
                    self.neo4j_server.cleanup_database_files()
                
                # Start the Neo4j server
                if self.neo4j_server.start():
                    # Server started successfully, now initialize the database manager
                    try:
                        # Use a slight delay to ensure the server is ready
                        time.sleep(5)
                        
                        # Check if timeout occurred
                        if self.neo4j_startup_timed_out:
                            log_message("Aborting Neo4j initialization due to timeout", True)
                            return
                        
                        # Initialize database manager with auth enabled
                        log_message("Attempting to connect to Neo4j...")
                        
                        # Use different database names for different pairs to ensure isolation
                        database_name = f"neo4j_{self.current_pair_name.replace(' ', '_').replace('-', '_')}"
                        
                        self.neo4j_manager = Neo4jDatabaseManager(
                            uri=f"bolt://localhost:{self.neo4j_server.NEO4J_PORT}",
                            username="neo4j",
                            password="neo4j",  # Use default password first, then change it
                            database=database_name,
                            db_name=self.db_name
                        )
                        
                        # Test connection
                        connection_retries = 3
                        for conn_attempt in range(connection_retries):
                            try:
                                if self.neo4j_manager.connect():
                                    log_message("Connected to Neo4j database successfully")
                                    
                                    # Ensure the database exists
                                    self.neo4j_manager.ensure_database_exists()
                                    
                                    # Initialize embeddings
                                    self.initialize_embeddings()
                                    
                                    # Cancel timeout
                                    timeout.cancel()
                                    
                                    # Signal that initialization is complete
                                    wx.PostEvent(self, DbInitEvent(success=True))
                                    
                                    return True
                                else:
                                    log_message(f"Database connection test failed on attempt {conn_attempt+1}/{connection_retries}", True)
                            except Exception as e:
                                log_message(f"Error testing database connection on attempt {conn_attempt+1}/{connection_retries}: {str(e)}", True)
                                
                            # Short delay before next connection attempt
                            time.sleep(2)
                    except Exception as e:
                        log_message(f"Error initializing database manager: {str(e)}", True)
                        log_message(traceback.format_exc(), True)
                
                # If we got here, there was a problem with this attempt
                log_message(f"Neo4j startup attempt {attempt+1}/{max_retries} failed, retrying...", True)
                
                # Stop any running server
                self.neo4j_server.stop()
                
                # Wait before next attempt
                time.sleep(3)
            
            # If we got here, all attempts failed
            log_message("All Neo4j startup attempts failed", True)
            
            # Signal failure
            if hasattr(self, 'db_init_complete_callback') and self.db_init_complete_callback:
                wx.PostEvent(self, DbInitEvent(success=False, error="Failed to start Neo4j server after multiple attempts"))
                
            # Cancel timeout
            timeout.cancel()
            
            return False
            
        except Exception as e:
            log_message(f"Error in Neo4j startup process: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            
            # Signal failure
            if hasattr(self, 'db_init_complete_callback') and self.db_init_complete_callback:
                wx.PostEvent(self, DbInitEvent(success=False, error=f"Error: {str(e)}"))
                
            # Cancel timeout
            timeout.cancel()
            
            return False
    
    def initialize_embeddings(self):
        """Initialize embeddings and vector store"""
        try:
            if not NEO4J_AVAILABLE or not LANGCHAIN_AVAILABLE or not EMBEDDINGS_AVAILABLE:
                log_message("Required packages for Neo4j/RAG are not available", True)
                # Post event to main thread
                wx.PostEvent(self, DbInitEvent(success=False, error="Required packages not available"))
                return
            
            log_message("Initializing Neo4j database manager...")
            
            # Get embeddings provider
            embeddings = self.get_embeddings_provider()
            if not embeddings:
                log_message("Failed to initialize embeddings provider", True)
                # Post event to main thread
                wx.PostEvent(self, DbInitEvent(success=False, error="Failed to initialize embeddings"))
                return
            
            # Get the selected model key
            model_key = None
            model_name = self.model_choice.GetStringSelection()
            for key, config in self.config.get("models", {}).items():
                if config.get("name") == model_name:
                    model_key = key
                    break
            
            if not model_key:
                model_key = "azure"  # Default to Azure OpenAI
            
            # Initialize Neo4j database manager
            self.neo4j_manager = Neo4jDatabaseManager(
                uri=f"bolt://localhost:{self.neo4j_server.NEO4J_PORT}",
                username="neo4j",
                password="neo4j_password",
                database="neo4j",
                db_name=self.db_name,
                model_key=model_key
            )
            
            # Initialize vector store
            self.neo4j_manager.initialize_vector_store(embeddings)
            
            # Mark as initialized
            self.db_initialized = True
            log_message("Database initialization completed successfully")
            
            # Post success event to main thread
            wx.PostEvent(self, DbInitEvent(success=True))
        except Exception as e:
            log_message(f"Error initializing embeddings: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            # Post failure event to main thread
            wx.PostEvent(self, DbInitEvent(success=False, error=str(e)))
    
    def get_embeddings_provider(self):
        """Initialize and return an embeddings provider"""
        try:
            # Get the selected model from combobox
            model_name = self.model_choice.GetStringSelection()
            
            # Get model config from the config
            model_config = None
            model_key = None
            for key, config in self.config.get("models", {}).items():
                if config.get("name") == model_name:
                    model_config = config
                    model_key = key
                    break
            
            if not model_config:
                log_message(f"No configuration found for model: {model_name}", True)
                return None
            
            # Import required modules
            try:
                from langchain_openai import OpenAIEmbeddings, AzureOpenAIEmbeddings
                from langchain_community.embeddings import FakeEmbeddings
            except ImportError:
                log_message("Failed to import OpenAI embeddings modules", True)
                return FakeEmbeddings(size=1536)
            
            # Initialize embeddings based on model type
            if model_key == "azure":
                # Get Azure OpenAI configuration from environment
                azure_key = os.environ.get(model_config.get("api_key_env"))
                azure_endpoint = os.environ.get(model_config.get("api_base_env"))
                api_version = model_config.get("api_version")
                embedding_deployment = model_config.get("embedding_deployment")
                
                if not all([azure_key, azure_endpoint, api_version, embedding_deployment]):
                    log_message("Missing Azure configuration parameters", True)
                    return FakeEmbeddings(size=1536)
                
                log_message("Using Azure OpenAI embeddings")
                return AzureOpenAIEmbeddings(
                    azure_endpoint=azure_endpoint,
                    openai_api_key=azure_key,
                    azure_deployment=embedding_deployment,
                    api_version=api_version
                )
            elif model_key == "openai":
                # Get OpenAI configuration from environment
                api_key = os.environ.get(model_config.get("api_key_env"))
                if not api_key:
                    log_message("OpenAI API key not found", True)
                    return FakeEmbeddings(size=1536)
                
                # OpenAI embeddings
                embedding_model = model_config.get("embedding_model", "text-embedding-3-small")
                log_message("Using OpenAI embeddings")
                return OpenAIEmbeddings(
                    api_key=api_key,
                    model=embedding_model
                )
            else:
                # Use fake embeddings for unsupported models
                log_message(f"Embeddings not supported for model: {model_name}", True)
                return FakeEmbeddings(size=1536)
            
        except Exception as e:
            log_message(f"Error initializing embeddings: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return FakeEmbeddings(size=1536)(f"Error initializing embeddings provider: {str(e)}", True)
            return None
    
    def force_java_config(self):
        """Run the force_java_config.py script"""
        try:
            log_message("Running force_java_config.py script...")
            
            # Show a status dialog
            status_dialog = wx.MessageDialog(
                self,
                "Fixing Neo4j Java configuration...\n"
                "The application will restart when complete.",
                "Fixing Configuration",
                wx.OK | wx.ICON_INFORMATION
            )
            status_dialog.ShowModal()
            status_dialog.Destroy()
            
            # Run the force_java_config.py script
            force_config_path = os.path.join(self.base_path, "force_java_config.py")
            if not os.path.exists(force_config_path):
                log_message("force_java_config.py script not found", True)
                wx.MessageBox(
                    "Could not find the force_java_config.py script. "
                    "Please ensure the script is in the application directory.",
                    "Script Not Found",
                    wx.OK | wx.ICON_ERROR
                )
                return
            
            # Make sure it's executable
            if platform.system().lower() != "windows":
                os.chmod(force_config_path, 0o755)
            
            # Run the script and wait for completion
            process = subprocess.run(
                [sys.executable, force_config_path],
                capture_output=True,
                text=True,
                check=False
            )
            
            if process.returncode == 0:
                log_message("Java configuration fixed successfully")
                wx.MessageBox(
                    "Neo4j Java configuration has been updated successfully.\n"
                    "The application will now restart.",
                    "Configuration Updated",
                    wx.OK | wx.ICON_INFORMATION
                )
                self.restart_application()
            else:
                log_message(f"Error running force_java_config.py: {process.stderr}", True)
                wx.MessageBox(
                    f"Failed to update Neo4j Java configuration.\n\n"
                    f"Error: {process.stderr}\n\n"
                    "You can continue using the application without Neo4j features.",
                    "Configuration Failed",
                    wx.OK | wx.ICON_ERROR
                )
        except Exception as e:
            log_message(f"Error running force_java_config.py: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error running force_java_config.py: {str(e)}\n\n"
                "You can continue using the application without Neo4j features.",
                "Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def install_java_for_neo4j(self):
        """Install Java 11 for Neo4j - safe for UI threading"""
        try:
            # Start Java installation in a background thread
            def run_installer():
                log_message("Starting automatic Java 11 installation...")
                success = self.neo4j_server.install_java()
                
                # Use wx.CallAfter to update UI from the main thread
                if success:
                    log_message("Java installation completed successfully")
                    wx.CallAfter(self.restart_application)
                else:
                    log_message("Failed to install Java 11", True)
                    wx.CallAfter(
                        wx.MessageBox,
                        "Failed to install Java 11.\n"
                        "You can continue using the application without Neo4j features,\n"
                        "or install Java 11 manually and restart the application.",
                        "Installation Failed",
                        wx.OK | wx.ICON_ERROR
                    )
            
            # Start the thread
            install_thread = threading.Thread(target=run_installer, daemon=True)
            install_thread.start()
            
        except Exception as e:
            log_message(f"Error initiating Java installation: {str(e)}", True)
            wx.MessageBox(
                f"Error starting Java installation: {str(e)}\n"
                "You can continue using the application without Neo4j features.",
                "Installation Error",
                wx.OK | wx.ICON_ERROR
            )
            
    def restart_application(self):
        """Restart the application after Java installation"""
        log_message("Restarting application after Java installation")
        try:
            # Stop Neo4j if it's running
            if hasattr(self, 'neo4j_server'):
                self.neo4j_server.stop()
            
            # Close Neo4j connection if open
            if self.neo4j_manager:
                self.neo4j_manager.close()
            
            # Get the path to the current executable
            if getattr(sys, 'frozen', False):
                # Running as compiled app
                app_path = sys.executable
                subprocess.Popen([app_path])
            else:
                # Running from script
                app_path = sys.executable
                script_path = os.path.abspath(__file__)
                subprocess.Popen([app_path, script_path])
            
            # Exit the current instance
            self.Destroy()
            sys.exit(0)
        except Exception as e:
            log_message(f"Error restarting application: {str(e)}", True)
            wx.MessageBox(
                "Failed to restart application. Please restart manually.",
                "Restart Failed",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_db_init_event(self, event):
        """Handle database initialization event"""
        if event.success:
            log_message("Database initialization successful")
            self.db_initialized = True
            
            # Update database status
            if hasattr(self, 'db_status'):
                self.db_status.SetLabel(f"Database: {self.current_pair_name} - Ready")
            
            # Initialize RAG chains
            self.initialize_rag_chains()
        else:
            log_message(f"Database initialization failed: {event.error}", True)
            
            # Update database status
            if hasattr(self, 'db_status'):
                self.db_status.SetLabel(f"Database: {self.current_pair_name} - Failed")
            
            # Even though Neo4j failed, we'll set up a minimal UI to allow document functionality
            # without the RAG/GraphRAG features
            wx.MessageBox(
                f"Neo4j database initialization failed: {event.error}\n\n"
                "You can still use basic document functionality but RAG features will be disabled.",
                "Database Error",
                wx.OK | wx.ICON_WARNING
            )
            
            # Create an empty placeholder for the neo4j_manager if needed
            if not hasattr(self, 'neo4j_manager') or self.neo4j_manager is None:
                class DummyManager:
                    def __init__(self):
                        self.connected = False
                        
                    def close(self):
                        pass
                        
                self.neo4j_manager = DummyManager()
            
            # Setup basic UI without database features
            if hasattr(self, 'rag_toggle'):
                self.rag_toggle.Enable(False)
            
            # Create a basic handler for the rag chain to avoid errors
            def dummy_rag_chain(query):
                return "RAG features are disabled because Neo4j database failed to initialize."
                
            self.rag_chain = dummy_rag_chain
    
    def initialize_rag_chains(self):
        """Initialize RAG chains for document querying"""
        try:
            if not self.neo4j_manager or not self.neo4j_manager.vector_store:
                log_message("RAG chains not initialized - vector store not available", True)
                return False

            log_message("Initializing combined RAG chain")
            
            # Get a client to use for the chain
            llm_client = self.get_llm_client()
            if not llm_client:
                log_message("RAG chain not initialized - LLM client not available", True)
                return False
                
            # Create combined RAG chain
            self.rag_chain = create_rag_chain(self.neo4j_manager, llm_client)
            if not self.rag_chain:
                log_message("Combined RAG chain initialization failed", True)
                wx.CallAfter(lambda: self.db_status.SetLabel("Database: Error"))
                return False
            else:
                log_message("Combined RAG chain initialized successfully")
                wx.CallAfter(lambda: self.db_status.SetLabel("Database: Ready"))
                return True
                
        except Exception as e:
            log_message(f"Error initializing RAG chain: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.CallAfter(lambda: self.db_status.SetLabel("Database: Error"))
            return False
    
    def on_rag_toggle(self, event):
        """Handle the RAG toggle checkbox"""
        try:
            is_enabled = self.rag_toggle.GetValue()
            log_message(f"RAG toggle set to: {is_enabled}")
            
            # Check if Neo4j is available before allowing RAG to be enabled
            if is_enabled and not self.db_initialized:
                log_message("Warning: Cannot enable RAG because Neo4j database is not available", True)
                wx.MessageBox(
                    "RAG features require a working Neo4j database, which is not available.\n\n"
                    "Possible reasons:\n"
                    "1. Java 11 or later is not installed (Neo4j requirement)\n"
                    "2. Neo4j server failed to start\n"
                    "3. Required packages are missing\n\n"
                    "To use RAG features, please install Java 11 or higher and restart the application.",
                    "RAG Unavailable",
                    wx.OK | wx.ICON_WARNING
                )
                # Turn off the toggle
                self.rag_toggle.SetValue(False)
                return
            
            if is_enabled and not self.neo4j_manager:
                log_message("Warning: RAG enabled but database not available", True)
                wx.MessageBox("RAG is enabled but the database is not available.\n"
                              "Document context will still be used, but RAG retrieval will be limited.",
                              "Warning", wx.OK | wx.ICON_WARNING)
        except Exception as e:
            log_message(f"Error in RAG toggle handler: {str(e)}", True)
            log_message(traceback.format_exc(), True)
    
    def on_close(self, event):
        """Handle window close event - stop Neo4j server"""
        try:
            # Save document info before closing
            self.save_document_info()
            
            # Stop the Neo4j server if it's running
            if hasattr(self, 'neo4j_server'):
                self.neo4j_server.stop()
            
            # Close Neo4j connection if open
            if self.neo4j_manager:
                self.neo4j_manager.close()
        except Exception as e:
            log_message(f"Error during shutdown: {str(e)}", True)
        
        # Destroy the window
        self.Destroy()
    
    def setup_ui(self):
        try:
            log_message("Setting up wxPython UI components")
            
            # Create status bar
            self.CreateStatusBar()
            self.SetStatusText("Ready")
            
            # Main panel
            panel = wx.Panel(self)
            
            # Main sizer
            main_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            # Left panel (Documents) - 1/3 of width
            left_panel = wx.Panel(panel)
            left_sizer = wx.BoxSizer(wx.VERTICAL)
            
            # Document section title
            doc_title = wx.StaticText(left_panel, label="Documents")
            font = doc_title.GetFont()
            font.SetPointSize(14)
            font.SetWeight(wx.FONTWEIGHT_BOLD)
            doc_title.SetFont(font)
            left_sizer.Add(doc_title, 0, wx.ALL, 10)
            
            # Upload button
            upload_btn = wx.Button(left_panel, label="Upload Document")
            upload_btn.Bind(wx.EVT_BUTTON, self.on_upload_document)
            left_sizer.Add(upload_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Set document priorities button
            priority_btn = wx.Button(left_panel, label="Set Document Priorities")
            priority_btn.Bind(wx.EVT_BUTTON, self.on_set_priorities)
            left_sizer.Add(priority_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # RAG Controls Section (new)
            rag_panel = wx.Panel(left_panel)
            rag_sizer = wx.BoxSizer(wx.VERTICAL)
            
            # RAG title
            rag_title = wx.StaticText(rag_panel, label="Knowledge Base (RAG)")
            rag_title.SetFont(font)  # Reuse font from above
            rag_sizer.Add(rag_title, 0, wx.ALL, 10)
            
            # Database pair management button
            db_pair_btn = wx.Button(rag_panel, label="Manage Database Pairs")
            db_pair_btn.SetToolTip("Create, switch, or delete database pairs")
            db_pair_btn.Bind(wx.EVT_BUTTON, self.on_manage_database_pairs)
            rag_sizer.Add(db_pair_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # RAG toggle
            self.rag_toggle = wx.CheckBox(rag_panel, label="Enable RAG/GraphRAG")
            self.rag_toggle.SetToolTip("Enable Retrieval Augmented Generation with document database")
            self.rag_toggle.Bind(wx.EVT_CHECKBOX, self.on_rag_toggle)
            rag_sizer.Add(self.rag_toggle, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Database actions panel
            db_actions_panel = wx.Panel(rag_panel)
            db_actions_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            # Upload to Database button
            upload_to_db_btn = wx.Button(db_actions_panel, label="Upload to Database")
            upload_to_db_btn.SetToolTip("Upload selected documents to database")
            upload_to_db_btn.Bind(wx.EVT_BUTTON, self.on_upload_to_database)
            db_actions_sizer.Add(upload_to_db_btn, 1, wx.RIGHT, 5)
            
            # Delete from Database button
            delete_from_db_btn = wx.Button(db_actions_panel, label="Delete from Database")
            delete_from_db_btn.SetToolTip("Delete selected documents from database")
            delete_from_db_btn.Bind(wx.EVT_BUTTON, self.on_delete_from_database)
            db_actions_sizer.Add(delete_from_db_btn, 1, wx.RIGHT, 5)

            # Delete All Documents button
            delete_all_btn = wx.Button(db_actions_panel, label="Delete All Documents")
            delete_all_btn.SetToolTip("Delete all documents from both Neo4j and vector databases")
            delete_all_btn.Bind(wx.EVT_BUTTON, self.on_delete_all_documents)
            db_actions_sizer.Add(delete_all_btn, 1)
            
            # Delete Everything button
            delete_everything_btn = wx.Button(db_actions_panel, label="Delete EVERYTHING (Full Wipe)")
            delete_everything_btn.SetToolTip("Delete ALL nodes and relationships from ALL Neo4j databases (irreversible!)")
            delete_everything_btn.Bind(wx.EVT_BUTTON, self.on_delete_everything_from_neo4j)
            db_actions_sizer.Add(delete_everything_btn, 1)
            
            db_actions_panel.SetSizer(db_actions_sizer)
            rag_sizer.Add(db_actions_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

            # Show Database Documents button
            show_db_docs_btn = wx.Button(rag_panel, label="Show Database Documents")
            show_db_docs_btn.SetToolTip("Show documents in vector database and Neo4j database")
            show_db_docs_btn.Bind(wx.EVT_BUTTON, self.on_show_database_documents)
            rag_sizer.Add(show_db_docs_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # GraphRAG/RAG selection
            rag_type_panel = wx.Panel(rag_panel)
            rag_type_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            # Add an explanatory text instead
            rag_info = wx.StaticText(rag_type_panel, label="Documents will be added to both vector database and knowledge graph.")
            rag_type_sizer.Add(rag_info, 1, wx.EXPAND)
            
            rag_type_panel.SetSizer(rag_type_sizer)
            rag_sizer.Add(rag_type_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Database status
            self.db_status = wx.StaticText(rag_panel, label=f"Database: {self.current_pair_name} - Initializing...")
            rag_sizer.Add(self.db_status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            rag_panel.SetSizer(rag_sizer)
            left_sizer.Add(rag_panel, 0, wx.EXPAND | wx.ALL, 10)
            
            # Document list in a scrolled panel
            self.doc_panel = scrolled.ScrolledPanel(left_panel, style=wx.SUNKEN_BORDER)
            self.doc_panel.SetAutoLayout(True)
            self.doc_panel.SetupScrolling()
            
            self.doc_sizer = wx.BoxSizer(wx.VERTICAL)
            self.doc_panel.SetSizer(self.doc_sizer)
            left_sizer.Add(self.doc_panel, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            left_panel.SetSizer(left_sizer)
            main_sizer.Add(left_panel, 1, wx.EXPAND | wx.ALL, 10)
            
            # Right panel (Chat) - 2/3 of width
            right_panel = wx.Panel(panel)
            right_sizer = wx.BoxSizer(wx.VERTICAL)
            
            # Chat section title
            chat_title = wx.StaticText(right_panel, label="RAG Assistant Chat")
            chat_title.SetFont(font)  # Reuse font from above
            right_sizer.Add(chat_title, 0, wx.ALL, 10)
            
            # Model selection
            model_panel = wx.Panel(right_panel)
            model_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            model_label = wx.StaticText(model_panel, label="Model:")
            model_sizer.Add(model_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
            
            # Get list of model names for the dropdown
            model_names = [model_info["name"] for model_key, model_info in self.config["models"].items()]
            
            # Set default model
            default_model_key = self.config.get("default_model", "openai")
            default_model_name = ""
            if default_model_key in self.config["models"]:
                default_model_name = self.config["models"][default_model_key]["name"]
            elif model_names:
                default_model_name = model_names[0]
            
            self.model_choice = wx.Choice(model_panel, choices=model_names)
            if default_model_name in model_names:
                self.model_choice.SetStringSelection(default_model_name)
            self.model_choice.Bind(wx.EVT_CHOICE, self.on_model_change)
            model_sizer.Add(self.model_choice, 1, wx.EXPAND)
            
            # Add settings button
            settings_btn = wx.Button(model_panel, label="Settings")
            settings_btn.SetToolTip("Configure API keys and other settings")
            settings_btn.Bind(wx.EVT_BUTTON, self.on_open_settings)
            model_sizer.Add(settings_btn, 0, wx.LEFT, 5)
            
            model_panel.SetSizer(model_sizer)
            right_sizer.Add(model_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Token Mode Selection
            token_mode_panel = wx.Panel(right_panel)
            token_mode_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            token_mode_label = wx.StaticText(token_mode_panel, label="Token Mode:")
            token_mode_sizer.Add(token_mode_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
            
            # Create radio buttons for token modes
            self.token_mode_quick = wx.RadioButton(token_mode_panel, label="Quick", style=wx.RB_GROUP)
            self.token_mode_standard = wx.RadioButton(token_mode_panel, label="Standard")
            self.token_mode_deep = wx.RadioButton(token_mode_panel, label="Deep")
            
            # Set default selection
            if self.token_mode == "Quick":
                self.token_mode_quick.SetValue(True)
            elif self.token_mode == "Deep":
                self.token_mode_deep.SetValue(True)
            else:
                self.token_mode_standard.SetValue(True)
            
            # Bind events
            self.token_mode_quick.Bind(wx.EVT_RADIOBUTTON, self.on_token_mode_change)
            self.token_mode_standard.Bind(wx.EVT_RADIOBUTTON, self.on_token_mode_change)
            self.token_mode_deep.Bind(wx.EVT_RADIOBUTTON, self.on_token_mode_change)
            
            token_mode_sizer.Add(self.token_mode_quick, 0, wx.RIGHT, 10)
            token_mode_sizer.Add(self.token_mode_standard, 0, wx.RIGHT, 10)
            token_mode_sizer.Add(self.token_mode_deep, 0)
            
            token_mode_panel.SetSizer(token_mode_sizer)
            right_sizer.Add(token_mode_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Chat management buttons
            chat_management_panel = wx.Panel(right_panel)
            chat_management_sizer = wx.BoxSizer(wx.HORIZONTAL)

            clear_all_btn = wx.Button(chat_management_panel, label="Clear All Chat")
            clear_all_btn.Bind(wx.EVT_BUTTON, self.on_clear_all_chat)
            chat_management_sizer.Add(clear_all_btn, 1, wx.RIGHT, 5)

            clear_last_btn = wx.Button(chat_management_panel, label="Clear Last Exchange")
            clear_last_btn.Bind(wx.EVT_BUTTON, self.on_clear_last_exchange)
            chat_management_sizer.Add(clear_last_btn, 1, wx.RIGHT, 5)

            edit_msg_btn = wx.Button(chat_management_panel, label="Edit Message")
            edit_msg_btn.Bind(wx.EVT_BUTTON, self.on_edit_message)
            chat_management_sizer.Add(edit_msg_btn, 1)

            chat_management_panel.SetSizer(chat_management_sizer)
            right_sizer.Add(chat_management_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Prompt library buttons (new)
            prompt_panel = wx.Panel(right_panel)
            prompt_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            save_prompt_btn = wx.Button(prompt_panel, label="Save Prompt")
            save_prompt_btn.Bind(wx.EVT_BUTTON, self.on_save_prompt)
            prompt_sizer.Add(save_prompt_btn, 1, wx.RIGHT, 5)
            
            load_prompt_btn = wx.Button(prompt_panel, label="Load Prompt")
            load_prompt_btn.Bind(wx.EVT_BUTTON, self.on_load_prompt)
            prompt_sizer.Add(load_prompt_btn, 1)
            
            prompt_panel.SetSizer(prompt_sizer)
            right_sizer.Add(prompt_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            
            # Chat display
            self.chat_display = wx.TextCtrl(right_panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.BORDER_SUNKEN)
            right_sizer.Add(self.chat_display, 2, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
            
            # User input label
            input_label = wx.StaticText(right_panel, label="Your message:")
            right_sizer.Add(input_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
            
            # User input area
            self.user_input = wx.TextCtrl(right_panel, style=wx.TE_MULTILINE | wx.BORDER_SUNKEN)
            right_sizer.Add(self.user_input, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
            
            # Send button
            send_btn = wx.Button(right_panel, label="Send")
            send_btn.Bind(wx.EVT_BUTTON, self.on_send_message)
            right_sizer.Add(send_btn, 0, wx.EXPAND | wx.ALL, 10)
            
            right_panel.SetSizer(right_sizer)
            main_sizer.Add(right_panel, 2, wx.EXPAND | wx.ALL, 10)
            
            # Set the sizer for the panel
            panel.SetSizer(main_sizer)
            
            # Refresh the document list to display any documents loaded from disk
            self.refresh_document_list()
            
            log_message("wxPython UI setup complete")
        except Exception as e:
            log_message(f"Error setting up UI: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(f"Error setting up UI: {str(e)}", "Error", wx.OK | wx.ICON_ERROR)
    
    def on_upload_document(self, event):
        """Handle document upload button event"""
        try:
            # Create and show the file dialog
            wildcard = "All files (*.*)|*.*|PDF Files (*.pdf)|*.pdf|DOCX Files (*.docx)|*.docx|Text Files (*.txt)|*.txt|Excel Files (*.xlsx)|*.xlsx|Markdown Files (*.md)|*.md"
            dialog = wx.FileDialog(
                self, message="Choose a file to upload",
                defaultDir=DOCS_DIR,
                defaultFile="",
                wildcard=wildcard,
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE
            )
            
            if dialog.ShowModal() == wx.ID_CANCEL:
                return
            
            # Get the selected path(s)
            paths = dialog.GetPaths()
            dialog.Destroy()
            
            # Documents directory
            documents_dir = DOCS_DIR
            os.makedirs(documents_dir, exist_ok=True)
            
            # Process each selected file
            for path in paths:
                try:
                    # Get the filename
                    filename = os.path.basename(path)
                    
                    # Check if document with this name is already in the list
                    if filename in self.documents:
                        # Ask user if they want to replace it
                        msg = f"Document '{filename}' already exists. Replace it?"
                        dlg = wx.MessageDialog(self, msg, "Confirm Replace", wx.YES_NO | wx.ICON_QUESTION)
                        result = dlg.ShowModal()
                        dlg.Destroy()
                        
                        if result != wx.ID_YES:
                            continue
                    
                    # Copy the file to the Documents directory (if not already there)
                    dest_path = os.path.join(documents_dir, filename)
                    if path != dest_path:
                        shutil.copy2(path, dest_path)
                    
                    # Load the document into memory (simplified for now)
                    file_extension = os.path.splitext(filename)[1].lower()
                    content = ""
                    
                    # Use appropriate method to read file based on extension
                    if file_extension == '.pdf':
                        try:
                            # Try loading with pypdf first
                            import pypdf
                            with open(dest_path, 'rb') as f:
                                pdf_reader = pypdf.PdfReader(f)
                                for page in pdf_reader.pages:
                                    content += page.extract_text() + "\n"
                            
                            # If content is too short, try alternate extraction methods
                            if len(content.strip()) < 100:
                                log_message(f"Limited text extracted from PDF {filename}, trying alternate methods")
                                
                                # Try alternative PDF extraction if available
                                try:
                                    # Try to import langchain PDF loader
                                    from langchain_community.document_loaders import PyPDFLoader
                                    pdf_doc = PyPDFLoader(dest_path).load()
                                    content = ""
                                    for page in pdf_doc:
                                        content += page.page_content + "\n"
                                    log_message(f"Used langchain PyPDFLoader for {filename}")
                                except ImportError:
                                    log_message(f"langchain PyPDFLoader not available", True)
                        except ImportError:
                            # Try langchain if pypdf is not installed
                            try:
                                from langchain_community.document_loaders import PyPDFLoader
                                pdf_doc = PyPDFLoader(dest_path).load()
                                content = ""
                                for page in pdf_doc:
                                    content += page.page_content + "\n"
                                log_message(f"Used langchain PyPDFLoader for {filename} (pypdf not available)")
                            except ImportError:
                                # Fallback if langchain is not installed
                                with open(dest_path, 'rb') as f:
                                    content = f"[PDF content not extracted - required modules not available]\n\nFile: {filename}"
                        
                        # If content is still very limited, warn the user
                        if len(content.strip()) < 100:
                            log_message(f"Warning: Limited text extracted from PDF {filename}. PDF may be scanned or have restricted permissions.", True)
                            content += "\n[Note: Limited text could be extracted from this PDF. It may be a scanned document or have security restrictions.]"
                    elif file_extension == '.docx':
                        try:
                            import docx
                            doc = docx.Document(dest_path)
                            for para in doc.paragraphs:
                                content += para.text + "\n"
                            log_message(f"Successfully extracted content from DOCX: {filename}")
                        except ImportError:
                            # Fallback if python-docx is not installed
                            content = f"[DOCX content not extracted - docx module not available]\n\nFile: {filename}"
                            log_message(f"Warning: python-docx module not available for {filename}", True)
                        except Exception as e:
                            content = f"[DOCX content not extracted - error: {str(e)}]\n\nFile: {filename}"
                            log_message(f"Error extracting DOCX content from {filename}: {str(e)}", True)
                    elif file_extension == '.xlsx':
                        try:
                            import openpyxl
                            # XLSX processing with row integrity preservation and metadata
                            content = f"Excel File: {filename}\n\n"
                            
                            # Store XLSX metadata for each row
                            xlsx_metadata = []
                            
                            # Load workbook
                            workbook = openpyxl.load_workbook(dest_path, read_only=True, data_only=True)
                            sheet_names = workbook.sheetnames
                            
                            log_message(f"Processing XLSX file: {filename} with {len(sheet_names)} sheets")
                            
                            for sheet_name in sheet_names:
                                try:
                                    content += f"=== Sheet: {sheet_name} ===\n"
                                    
                                    # Get the worksheet
                                    worksheet = workbook[sheet_name]
                                    
                                    # Process rows with integrity preservation
                                    max_rows_to_process = 10000  # Limit total rows to prevent memory issues
                                    rows_processed = 0
                                    
                                    # Get header row first
                                    header_row = []
                                    for cell in worksheet[1]:
                                        header_row.append(str(cell.value) if cell.value is not None else "")
                                    
                                    # Add header to content
                                    if any(header_row):
                                        content += "Header: " + " | ".join(header_row) + "\n"
                                        content += "-" * (len(" | ".join(header_row)) + 8) + "\n"
                                    
                                    # Process data rows
                                    for row_idx, row in enumerate(worksheet.iter_rows(min_row=2, values_only=True), start=2):
                                        if rows_processed >= max_rows_to_process:
                                            content += f"\n[Note: Showing first {max_rows_to_process} rows due to memory constraints]\n"
                                            break
                                        
                                        # Convert row to string while preserving row integrity
                                        row_values = []
                                        for cell_value in row:
                                            if cell_value is not None:
                                                # Handle different data types appropriately
                                                if isinstance(cell_value, (int, float)):
                                                    row_values.append(str(cell_value))
                                                elif isinstance(cell_value, str):
                                                    row_values.append(cell_value)
                                                else:
                                                    row_values.append(str(cell_value))
                                            else:
                                                row_values.append("")
                                        
                                        # Join row values with separator to maintain row integrity
                                        row_content = " | ".join(row_values)
                                        if row_content.strip():  # Only add non-empty rows
                                            content += f"Row {row_idx}: {row_content}\n"
                                            
                                            # Store metadata for this row
                                            row_metadata = {
                                                "source_file": dest_path,
                                                "sheet_name": sheet_name,
                                                "row_number": row_idx,
                                                "column_values": row_values.copy(),  # Store original cell values
                                                "header_row": header_row.copy() if header_row else []
                                            }
                                            xlsx_metadata.append(row_metadata)
                                            
                                            rows_processed += 1
                                    
                                    content += f"\n[Sheet '{sheet_name}' processed - {rows_processed} data rows shown]\n\n"
                                    
                                    # Force garbage collection after each sheet
                                    force_garbage_collection()
                                    
                                except Exception as sheet_error:
                                    log_message(f"Error processing sheet '{sheet_name}': {str(sheet_error)}", True)
                                    content += f"[Error processing sheet '{sheet_name}']\n\n"
                            
                            # Close workbook to free memory
                            workbook.close()
                            
                            # Store XLSX metadata in the documents dictionary for later use
                            self.xlsx_metadata[filename] = xlsx_metadata
                            
                            log_message(f"Successfully extracted content from XLSX: {filename} with {len(xlsx_metadata)} rows of metadata")
                            
                        except ImportError:
                            content = f"[XLSX content not extracted - openpyxl module not available]\n\nFile: {filename}"
                            log_message(f"Warning: openpyxl module not available for {filename}", True)
                        except Exception as e:
                            content = f"[XLSX content not extracted - error: {str(e)}]\n\nFile: {filename}"
                            log_message(f"Error extracting XLSX content from {filename}: {str(e)}", True)
                    else:
                        # Plain text or markdown
                        try:
                            with open(dest_path, 'r', encoding='utf-8') as f:
                                content = f.read()
                        except UnicodeDecodeError:
                            # Try another encoding if UTF-8 fails
                            try:
                                with open(dest_path, 'r', encoding='latin-1') as f:
                                    content = f.read()
                            except Exception as e:
                                content = f"[Error reading file: {str(e)}]\n\nFile: {filename}"
                    
                    # Note: We're not automatically adding documents to the database anymore.
                    # Users should select documents and click the "Upload to Database" button to add them.
                    
                    # Store document with default priority
                    self.documents[filename] = content
                    if filename not in self.document_priorities:
                        self.document_priorities[filename] = "Medium"
                    
                    # Add document to the UI
                    self.add_document_to_ui(filename)
                    
                    log_message(f"Document uploaded: {filename}")
                except Exception as e:
                    log_message(f"Error processing document '{path}': {str(e)}", True)
                    log_message(traceback.format_exc(), True)
                    wx.MessageBox(
                        f"Error processing document '{os.path.basename(path)}':\n{str(e)}",
                        "Upload Error",
                        wx.OK | wx.ICON_ERROR
                    )
            
            # Save document info to disk after all uploads
            self.save_document_info()
            
        except Exception as e:
            log_message(f"Error in document upload: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error uploading document:\n{str(e)}",
                "Upload Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def add_document_to_ui(self, filename):
        """Add a document to the UI list"""
        try:
            # Create a panel for this document
            doc_item_panel = wx.Panel(self.doc_panel)
            doc_item_sizer = wx.BoxSizer(wx.HORIZONTAL)
            
            # Document checkbox
            doc_check = wx.CheckBox(doc_item_panel, label=filename)
            # Set checkbox state based on saved selection
            if filename in self.document_selections:
                doc_check.SetValue(self.document_selections[filename])
            else:
                # Default to checked for new documents
                doc_check.SetValue(True)
                self.document_selections[filename] = True
            # Bind checkbox change event to save state
            doc_check.Bind(wx.EVT_CHECKBOX, lambda evt, name=filename: self.on_document_selection_change(evt, name))
            doc_item_sizer.Add(doc_check, 1, wx.EXPAND | wx.RIGHT, 5)
            
            # Delete button
            delete_btn = wx.Button(doc_item_panel, label="X", size=(25, 25))
            delete_btn.SetToolTip("Remove document")
            delete_btn.Bind(wx.EVT_BUTTON, lambda evt, name=filename: self.on_delete_document(evt, name))
            doc_item_sizer.Add(delete_btn, 0)
            
            doc_item_panel.SetSizer(doc_item_sizer)
            
            # Add to documents panel
            self.doc_sizer.Add(doc_item_panel, 0, wx.EXPAND | wx.ALL, 5)
            
            # Refresh the UI
            self.doc_panel.Layout()
            self.doc_sizer.Layout()
        except Exception as e:
            log_message(f"Error adding document to UI: {str(e)}", True)
    
    def on_delete_document(self, event, filename):
        """Handle document deletion"""
        try:
            # Confirm deletion
            dlg = wx.MessageDialog(
                self, 
                f"Are you sure you want to remove '{filename}'?", 
                "Confirm Deletion", 
                wx.YES_NO | wx.ICON_QUESTION
            )
            result = dlg.ShowModal()
            dlg.Destroy()
            
            if result != wx.ID_YES:
                return
            
            # Remove from memory
            if filename in self.documents:
                del self.documents[filename]
            
            if filename in self.document_priorities:
                del self.document_priorities[filename]
            
            # Remove from database if RAG is enabled
            if self.db_initialized and self.neo4j_manager:
                # Create a document ID consistent with upload
                import hashlib
                doc_id = hashlib.md5(filename.encode()).hexdigest()
                
                # Try to remove from database
                if self.neo4j_manager.remove_document(doc_id):
                    log_message(f"Document '{filename}' removed from database")
                else:
                    log_message(f"Document '{filename}' not found in database or could not be removed", True)
            
            # Refresh the document list
            self.refresh_document_list()
            
            # Save document info to disk
            self.save_document_info()
            
            log_message(f"Document removed: {filename}")
        except Exception as e:
            log_message(f"Error removing document: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error removing document:\n{str(e)}",
                "Deletion Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_upload_to_database(self, event):
        """Upload selected documents to the database without deleting them first"""
        try:
            # Check if database is ready
            if not self.db_initialized or not self.neo4j_manager:
                wx.MessageBox(
                    "Database is not initialized. Please make sure Neo4j is running and try again.",
                    "Database Not Ready",
                    wx.OK | wx.ICON_ERROR
                )
                return
            
            # Get selected documents
            selected_docs = []
            for child in self.doc_panel.GetChildren():
                for grandchild in child.GetChildren():
                    if isinstance(grandchild, wx.CheckBox) and grandchild.GetValue():
                        filename = grandchild.GetLabel()
                        if filename in self.documents:
                            selected_docs.append(filename)
            
            if not selected_docs:
                wx.MessageBox(
                    "No documents selected. Please select documents to upload to the database.",
                    "No Selection",
                    wx.OK | wx.ICON_INFORMATION
                )
                return
            
            # Show progress dialog
            progress_dlg = wx.ProgressDialog(
                "Uploading Documents",
                f"Uploading {len(selected_docs)} documents to database...",
                maximum=len(selected_docs),
                parent=self,
                style=wx.PD_APP_MODAL | wx.PD_AUTO_HIDE
            )
            
            # Upload each selected document
            successful = 0
            for i, filename in enumerate(selected_docs):
                progress_dlg.Update(i, f"Uploading {filename}...")
                content = self.documents[filename]
                
                # Skip if content is empty or just a placeholder message
                if not content or content.startswith("[PDF content not extracted"):
                    log_message(f"Skipping '{filename}' - no content could be extracted", True)
                    wx.MessageBox(
                        f"Cannot upload '{filename}' because no content could be extracted from it.\n\nPlease try a different PDF reader software to extract the text first, then save it as a text file and upload that instead.",
                        "Upload Error",
                        wx.OK | wx.ICON_ERROR
                    )
                    continue
                
                # Create a unique document ID
                import hashlib
                doc_id = hashlib.md5(filename.encode()).hexdigest()
                
                # Get file extension to check if it's a PDF
                file_extension = os.path.splitext(filename)[1].lower()
                if file_extension == '.pdf':
                    log_message(f"Processing PDF document: {filename}")
                
                # Handle XLSX files differently - create batch documents for groups of rows
                if file_extension == '.xlsx' and filename in self.xlsx_metadata:
                    log_message(f"Processing XLSX document with {len(self.xlsx_metadata[filename])} rows using batch chunking: {filename}")
                    
                    # Process rows in batches
                    xlsx_success = 0
                    xlsx_metadata_list = self.xlsx_metadata[filename]
                    
                    # Group rows into batches
                    for batch_start in range(0, len(xlsx_metadata_list), XLSX_BATCH_SIZE):
                        batch_end = min(batch_start + XLSX_BATCH_SIZE, len(xlsx_metadata_list))
                        batch_metadata = xlsx_metadata_list[batch_start:batch_end]
                        
                        # Create batch document ID
                        batch_doc_id = f"{doc_id}_batch_{batch_start//XLSX_BATCH_SIZE + 1}"
                        
                        # Create batch content by joining multiple rows
                        batch_content_parts = []
                        row_numbers = []
                        all_column_values = []
                        
                        for row_metadata in batch_metadata:
                            row_content = f"Row {row_metadata['row_number']}: {' | '.join(row_metadata['column_values'])}"
                            batch_content_parts.append(row_content)
                            row_numbers.append(row_metadata['row_number'])
                            all_column_values.append(row_metadata['column_values'])
                        
                        batch_content = "\n".join(batch_content_parts)
                        
                        # Create enhanced metadata for this batch
                        batch_enhanced_metadata = {
                            "filename": filename,
                            "file_type": "xlsx",
                            "priority": self.document_priorities.get(filename, "Medium"),
                            "source_file": batch_metadata[0]["source_file"],  # Use first row's source file
                            "sheet_name": batch_metadata[0]["sheet_name"],   # Use first row's sheet name
                            "row_start": min(row_numbers),
                            "row_end": max(row_numbers),
                            "rows_included": row_numbers,
                            "header_row": batch_metadata[0]["header_row"],   # Use first row's header
                            "column_values": all_column_values,  # Keep all row data arrays
                            "is_xlsx_batch": True,
                            "batch_size": len(batch_metadata)
                        }
                        
                        # Add this batch to the database
                        batch_success = self.neo4j_manager.add_document(
                            document_id=batch_doc_id,
                            title=f"{filename} - Rows {min(row_numbers)}-{max(row_numbers)}",
                            content=batch_content,
                            metadata=batch_enhanced_metadata
                        )
                        
                        if batch_success:
                            xlsx_success += 1
                            log_message(f"Added XLSX batch {batch_start//XLSX_BATCH_SIZE + 1} (rows {min(row_numbers)}-{max(row_numbers)}) to database")
                    
                    success = xlsx_success > 0
                    log_message(f"Processed {xlsx_success} XLSX batches from {filename} (reduced from {len(xlsx_metadata_list)} individual rows)")
                    
                else:
                    # Handle other file types normally
                    log_message(f"Adding document {doc_id} to database: {filename}")
                    
                    # Add to vector store
                    success = self.neo4j_manager.add_document(
                        document_id=doc_id,
                        title=filename,
                        content=content,
                        metadata={
                            "filename": filename, 
                            "file_type": file_extension[1:] if file_extension else "unknown",
                            "priority": self.document_priorities.get(filename, "Medium")
                        }
                    )
                
                if success:
                    successful += 1
                    log_message(f"Added document '{filename}' to database")
                else:
                    log_message(f"Failed to add document '{filename}' to database", True)
            
            progress_dlg.Destroy()
            
            # Show result message
            if successful > 0:
                wx.MessageBox(
                    f"Successfully uploaded {successful} of {len(selected_docs)} documents to the database.",
                    "Upload Complete",
                    wx.OK | wx.ICON_INFORMATION
                )
            else:
                wx.MessageBox(
                    "Failed to upload any documents to the database. Please check the logs for details.",
                    "Upload Failed",
                    wx.OK | wx.ICON_ERROR
                )
        except Exception as e:
            log_message(f"Error uploading documents to database: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error uploading documents to database: {str(e)}",
                "Upload Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_delete_from_database(self, event):
        """Delete selected documents from the database without removing them from the UI"""
        try:
            # Check if database is ready
            if not self.db_initialized or not self.neo4j_manager:
                wx.MessageBox(
                    "Database is not initialized. Please make sure Neo4j is running and try again.",
                    "Database Not Ready",
                    wx.OK | wx.ICON_ERROR
                )
                return
            
            # Get selected documents
            selected_docs = []
            for child in self.doc_panel.GetChildren():
                for grandchild in child.GetChildren():
                    if isinstance(grandchild, wx.CheckBox) and grandchild.GetValue():
                        filename = grandchild.GetLabel()
                        if filename in self.documents:
                            selected_docs.append(filename)
            
            if not selected_docs:
                wx.MessageBox(
                    "No documents selected. Please select documents to delete from the database.",
                    "No Selection",
                    wx.OK | wx.ICON_INFORMATION
                )
                return
            
            # Confirm deletion
            dlg = wx.MessageDialog(
                self, 
                f"Are you sure you want to delete {len(selected_docs)} documents from the database? This will not remove them from your local documents list.",
                "Confirm Database Deletion", 
                wx.YES_NO | wx.ICON_QUESTION
            )
            result = dlg.ShowModal()
            dlg.Destroy()
            
            if result != wx.ID_YES:
                return
            
            # Show progress dialog
            progress_dlg = wx.ProgressDialog(
                "Deleting Documents",
                f"Deleting {len(selected_docs)} documents from database...",
                maximum=len(selected_docs),
                parent=self,
                style=wx.PD_APP_MODAL | wx.PD_AUTO_HIDE
            )
            
            # Delete each selected document from the database
            successful = 0
            for i, filename in enumerate(selected_docs):
                progress_dlg.Update(i, f"Deleting {filename}...")
                
                # Create a document ID consistent with upload
                import hashlib
                doc_id = hashlib.md5(filename.encode()).hexdigest()
                
                # Only delete from the current logical db_name
                if self.neo4j_manager.remove_document(doc_id, self.db_name):
                    successful += 1
                    log_message(f"Removed document '{filename}' from database")
                else:
                    log_message(f"Failed to remove document '{filename}' from database", True)
            
            progress_dlg.Destroy()
            
            # Show result message
            if successful > 0:
                wx.MessageBox(
                    f"Successfully deleted {successful} of {len(selected_docs)} documents from the database.",
                    "Deletion Complete",
                    wx.OK | wx.ICON_INFORMATION
                )
            else:
                wx.MessageBox(
                    "Failed to delete any documents from the database. Please check the logs for details.",
                    "Deletion Failed",
                    wx.OK | wx.ICON_ERROR
                )
        except Exception as e:
            log_message(f"Error deleting documents from database: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error deleting documents from database: {str(e)}",
                "Deletion Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_delete_all_documents(self, event):
        """Handle delete all documents button event"""
        try:
            if not self.neo4j_manager or not self.neo4j_manager.connected:
                wx.MessageBox(
                    "Not connected to Neo4j database. Please ensure the database is running.",
                    "Connection Error",
                    wx.OK | wx.ICON_ERROR
                )
                return

            # Show confirmation dialog
            confirm = wx.MessageBox(
                f"Are you sure you want to delete ALL documents from the current database pair '{self.current_pair_name}'?\n\n"
                "This action cannot be undone, but you can upload the documents again later.",
                "Confirm Delete All",
                wx.YES_NO | wx.ICON_WARNING
            )

            if confirm == wx.YES:
                # Delete all documents only from the current logical db_name
                success = self.neo4j_manager.delete_all_documents(self.db_name)
                
                if success:
                    wx.MessageBox(
                        "All documents have been successfully deleted from both databases.",
                        "Deletion Complete",
                        wx.OK | wx.ICON_INFORMATION
                    )
                    # Refresh the document list
                    self.refresh_document_list()
                else:
                    wx.MessageBox(
                        "Failed to delete all documents. Please check the logs for details.",
                        "Deletion Failed",
                        wx.OK | wx.ICON_ERROR
                    )
        except Exception as e:
            log_message(f"Error deleting all documents: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error deleting all documents: {str(e)}",
                "Deletion Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def refresh_document_list(self):
        """Refresh the document list in the UI with proper auto-refresh"""
        try:
            # Clear the current document list
            self.doc_sizer.Clear(True)
            
            # Re-add all documents
            for filename in sorted(self.documents.keys()):
                self.add_document_to_ui(filename)
            
            # Force proper layout refresh
            self.doc_panel.Layout()
            self.doc_sizer.Layout()
            
            # Force the scrolled window to update
            if hasattr(self, 'doc_scroll'):
                self.doc_scroll.Layout()
                self.doc_scroll.Refresh()
            
            # Force the main window to update
            self.Layout()
            self.Refresh()
            
            log_message(f"Document list refreshed: {len(self.documents)} documents")
        except Exception as e:
            log_message(f"Error refreshing document list: {str(e)}", True)
    
    def on_document_selection_change(self, event, filename):
        """Handle document checkbox state change"""
        try:
            checkbox = event.GetEventObject()
            is_checked = checkbox.GetValue()
            self.document_selections[filename] = is_checked
            
            # Save document info to persist selection state
            self.save_document_info()
            
            log_message(f"Document selection updated: {filename} = {is_checked}")
        except Exception as e:
            log_message(f"Error updating document selection: {str(e)}", True)
    
    def on_set_priorities(self, event):
        """Handle setting document priorities"""
        try:
            if not self.documents:
                wx.MessageBox("No documents to prioritize", "No Documents", wx.OK | wx.ICON_INFORMATION)
                return
            
            # Show the dialog
            dialog = DocumentPriorityDialog(self, list(self.documents.keys()), self.document_priorities)
            result = dialog.ShowModal()
            
            if result == wx.ID_OK:
                # Get the updated priorities
                self.document_priorities = dialog.get_priorities()
                log_message("Document priorities updated")
                
                # Save document info to persist priorities
                self.save_document_info()
            
            dialog.Destroy()
        except Exception as e:
            log_message(f"Error setting document priorities: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error setting document priorities:\n{str(e)}",
                "Priority Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_save_prompt(self, event):
        """Handle saving a prompt to the library"""
        try:
            # Get the current prompt text
            current_prompt = self.user_input.GetValue().strip()
            
            if not current_prompt:
                wx.MessageBox("Please enter a prompt to save", "Empty Prompt", wx.OK | wx.ICON_INFORMATION)
                return
            
            # Show the dialog
            dialog = PromptLibraryDialog(self, mode="save", current_prompt=current_prompt)
            result = dialog.ShowModal()
            
            if result == wx.ID_OK:
                # Get the prompt name and save it
                prompt_name = dialog.get_prompt_name()
                if prompt_name:
                    # Ensure prompts directory exists
                    prompts_dir = os.path.join(DATA_PATH, "Prompts")
                    os.makedirs(prompts_dir, exist_ok=True)
                    
                    # Save the prompt as JSON
                    prompt_path = os.path.join(prompts_dir, f"{prompt_name}.json")
                    prompt_data = {"content": current_prompt}
                    with open(prompt_path, 'w', encoding='utf-8') as f:
                        json.dump(prompt_data, f, ensure_ascii=False, indent=2)
                    
                    log_message(f"Prompt saved as: {prompt_name}")
                    wx.MessageBox(f"Prompt saved as: {prompt_name}", "Prompt Saved", wx.OK | wx.ICON_INFORMATION)
            
            dialog.Destroy()
        except Exception as e:
            log_message(f"Error saving prompt: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error saving prompt:\n{str(e)}",
                "Save Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_load_prompt(self, event):
        # Open prompt library dialog in load mode
        dialog = PromptLibraryDialog(self, mode="load")
        if dialog.ShowModal() == wx.ID_OK:
            prompt_content = dialog.get_prompt_content()
            if prompt_content:
                self.user_input.SetValue(prompt_content)
        dialog.Destroy()
        
    def get_current_token_profile(self):
        """Get the current token profile based on selected mode"""
        return TOKEN_PROFILES.get(self.token_mode, TOKEN_PROFILES[DEFAULT_TOKEN_MODE])
    
    def on_token_mode_change(self, event):
        """Handle token mode selection change"""
        try:
            # Determine which mode was selected
            if self.token_mode_quick.GetValue():
                self.token_mode = "Quick"
            elif self.token_mode_deep.GetValue():
                self.token_mode = "Deep"
            else:
                self.token_mode = "Standard"
            
            # Get the token profile for the selected mode
            token_profile = TOKEN_PROFILES[self.token_mode]
            
            # Log the mode change with budget information
            log_message(f"[TOKEN_MODE] Changed to {self.token_mode} mode: input={token_profile['input_budget']:,} reserve={token_profile['reserve']:,} -> chunk_budget={token_profile['input_budget'] - token_profile['reserve']:,}; output={token_profile['output_budget']:,}")
            
            # Update status bar to show current mode
            self.SetStatusText(f"Token Mode: {self.token_mode} (Input: {token_profile['input_budget']:,}, Output: {token_profile['output_budget']:,})")
            
        except Exception as e:
            log_message(f"Error changing token mode: {str(e)}", True)

    def on_model_change(self, event):
        """Handle model selection change"""
        try:
            # Get the selected model key
            model_key = None
            model_name = self.model_choice.GetStringSelection()
            for key, config in self.config.get("models", {}).items():
                if config.get("name") == model_name:
                    model_key = key
                    break
            
            if not model_key:
                log_message(f"No configuration found for model: {model_name}", True)
                return
            
            log_message(f"Switching to model: {model_name}")
            
            # Close current database connections
            if self.neo4j_manager:
                try:
                    self.neo4j_manager.close()
                except:
                    pass
                self.neo4j_manager = None
            
            if self.neo4j_server:
                try:
                    self.neo4j_server.stop()
                except:
                    pass
                self.neo4j_server = None
            
            # Reset database state
            self.db_initialized = False
            self.rag_chain = None
            
            # Update UI
            if hasattr(self, 'db_status'):
                self.db_status.SetLabel("Database: Initializing...")
            
            # Initialize new database with the selected model
            threading.Thread(target=self.initialize_database, daemon=True).start()
            
            # Clear chat history for new context
            self.conversation_history = []
            if hasattr(self, 'chat_display'):
                self.chat_display.SetValue("")
            
            log_message(f"Successfully switched to model: {model_name}")
        except Exception as e:
            log_message(f"Error switching model: {str(e)}", True)
            log_message(traceback.format_exc(), True)
    
    def on_open_settings(self, event):
        """Open the settings dialog"""
        try:
            dialog = SettingsDialog(self, self.config)
            if dialog.ShowModal() == wx.ID_OK:
                # Refresh the UI or apply changes as needed
                log_message("Settings saved successfully")
                
                # Optionally reload environment variables to ensure they're available
                load_env_variables()
            dialog.Destroy()
        except Exception as e:
            log_message(f"Error opening settings dialog: {str(e)}", True)
            wx.MessageBox(
                f"Error opening settings dialog: {str(e)}",
                "Settings Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_clear_all_chat(self, event):
        """Clear all chat history"""
        try:
            # Confirm before clearing
            dlg = wx.MessageDialog(
                self, 
                "Are you sure you want to clear the entire conversation?", 
                "Confirm Clear All", 
                wx.YES_NO | wx.ICON_QUESTION
            )
            result = dlg.ShowModal()
            dlg.Destroy()
            
            if result != wx.ID_YES:
                return
                
            # Clear conversation history
            self.conversation_history = []
            
            # Clear chat display
            self.chat_display.Clear()
            self.message_positions = []
            
            log_message("Chat history cleared")
        except Exception as e:
            log_message(f"Error clearing chat: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            wx.MessageBox(
                f"Error clearing chat:\n{str(e)}",
                "Clear Error",
                wx.OK | wx.ICON_ERROR
            )
    
    def on_clear_last_exchange(self, event):
        try:
            if len(self.conversation_history) >= 2:
                # Remove last assistant and user messages (one exchange)
                self.conversation_history = self.conversation_history[:-2]
                
                # Redraw chat display
                self.chat_display.Clear()
                self.message_positions = []
                
                for msg in self.conversation_history:
                    sender = "You" if msg["role"] == "user" else "Assistant"
                    self.append_to_chat(msg["content"], sender)
                
                log_message("Last exchange cleared")
                self.SetStatusText("Last exchange cleared")
            else:
                self.SetStatusText("No complete exchanges to clear")
        except Exception as e:
            error_msg = f"Error clearing last exchange: {str(e)}"
            log_message(error_msg, True)
            log_message(traceback.format_exc(), True)
            self.SetStatusText(error_msg)

    def on_edit_message(self, event):
        try:
            # First, store the current position of each message to enable selection
            if not self.message_positions:
                # If we haven't tracked positions yet, we need to rebuild this list
                self.rebuild_message_positions()
            
            # Create a dialog to select which message to edit
            messages = []
            for i, msg in enumerate(self.conversation_history):
                role = "You" if msg["role"] == "user" else "Assistant"
                # Truncate message for display in selection dialog
                content = msg["content"]
                if len(content) > 50:
                    content = content[:47] + "..."
                messages.append(f"{i+1}. {role}: {content}")
            
            # Show message selection dialog
            dialog = wx.SingleChoiceDialog(
                self, "Select a message to edit:", "Edit Message", messages)
            
            if dialog.ShowModal() == wx.ID_OK:
                selected_index = dialog.GetSelection()
                dialog.Destroy()
                
                # Now show edit dialog for the selected message
                edit_dialog = MessageEditDialog(
                    self, self.conversation_history[selected_index]["content"])
                
                if edit_dialog.ShowModal() == wx.ID_OK:
                    # Update the message with edited content
                    edited_content = edit_dialog.GetMessage()
                    self.conversation_history[selected_index]["content"] = edited_content
                    
                    # Store original message role
                    edited_message_role = self.conversation_history[selected_index]["role"]
                    
                    # Redraw chat display up to the edited message
                    self.chat_display.Clear()
                    self.message_positions = []
                    
                    # Display all messages up to and including the edited one
                    for i, msg in enumerate(self.conversation_history[:selected_index+1]):
                        sender = "You" if msg["role"] == "user" else "Assistant"
                        self.append_to_chat(msg["content"], sender)
                    
                    # Remove all messages after the edited one
                    self.conversation_history = self.conversation_history[:selected_index+1]
                    
                    # Only process the message if it's a user message
                    if edited_message_role == "user":
                        # Disable input during processing
                        self.user_input.Disable()
                        self.SetStatusText("Processing edited message...")
                        
                        # Create a copy of the edited message content for processing
                        message_to_process = edited_content
                        
                        # Process the edited message in a separate thread to avoid UI freezing
                        threading.Thread(
                            target=self.process_edited_message,
                            args=(message_to_process, selected_index),
                            daemon=True
                        ).start()
                    else:
                        # If editing an assistant message, just update the UI
                        log_message("Assistant message edited, not reprocessing")
                        self.SetStatusText("Message edited successfully")
                
                edit_dialog.Destroy()
            else:
                dialog.Destroy()
        except Exception as e:
            error_msg = f"Error editing message: {str(e)}"
            log_message(error_msg, True)
            log_message(traceback.format_exc(), True)
            self.SetStatusText(error_msg)
    
    def process_edited_message(self, message_content, message_index):
        """Process an edited message with proper error handling for all LLM types"""
        try:
            # Get LLM client instance
            llm_client = self.get_llm_client()
            if not llm_client:
                error_msg = "Could not initialize language model. Please check your configuration."
                wx.CallAfter(self.handle_edit_error, error_msg)
                return
            
            # Initialize streaming response container
            self.current_streaming_response = ""
            
            # Create a system prompt with conversation context (shortened version) - ALWAYS USE USER'S SYSTEM PROMPT
            system_prompt = self.config.get("system_prompt", "You are a helpful RAG assistant.")
            
            # Process streaming response
            response_chunks = []
            
            # Define the callback for streaming updates
            def update_response_callback(chunk):
                # Post event to main thread for UI update
                # Make sure we're passing a string to the StreamEvent
                if isinstance(chunk, str):
                    evt = StreamEvent(text=chunk)
                    wx.PostEvent(self, evt)
                else:
                    # If not a string, convert it
                    evt = StreamEvent(text=str(chunk))
                    wx.PostEvent(self, evt)
            
            # Check if RAG is enabled - mirroring the process_message function logic
            if hasattr(self, 'rag_toggle') and self.rag_toggle.GetValue():
                if self.rag_chain:
                    log_message("Using RAG for edited message response")
                    try:
                        # Get selected document IDs for filtering
                        selected_doc_ids = get_selected_document_ids(self)
                        log_message(f"[RAG EDIT] Using document filtering with selected IDs: {selected_doc_ids}")
                        
                        # For RAG responses, we need to use streaming if available
                        # or explicitly handle the response
                        response = self.rag_chain(message_content)
                        # If it's not a streaming response, manually handle it
                        wx.CallAfter(self.handle_edited_response, response)
                        return
                    except Exception as rag_error:
                        log_message(f"Error using RAG chain: {str(rag_error)}", True)
                        # Fall back to direct query if RAG fails
            
            # If RAG isn't enabled or failed, use document context approach
            # Get selected documents
            selected_docs = []
            for child in self.doc_panel.GetChildren():
                for grandchild in child.GetChildren():
                    if isinstance(grandchild, wx.CheckBox) and grandchild.GetValue():
                        filename = grandchild.GetLabel()
                        if filename in self.documents:
                            content = self.documents[filename]
                            # Get priority and sort accordingly
                            priority = self.document_priorities.get(filename, "Medium")
                            priority_value = {"High": 3, "Medium": 2, "Low": 1}.get(priority, 2)
                            selected_docs.append((filename, content, priority_value))
            
            # Sort docs by priority (highest first)
            selected_docs.sort(key=lambda x: x[2], reverse=True)
            
            # Build document context
            doc_context = ""
            if selected_docs:
                doc_context = "Here are the relevant documents:\n\n"
                for filename, content, _ in selected_docs:
                    doc_context += f"[{filename}]\n{content}\n\n"
            
            # Build full prompt with document context - ALWAYS USE USER'S SYSTEM PROMPT AND USER PROMPT
            full_prompt = f"{system_prompt}\n\n{doc_context}USER'S SPECIFIC REQUEST:\n{message_content}\n\nCRITICAL INSTRUCTIONS:\n1. ALWAYS follow the user's specific request exactly as stated above\n2. If the user specified specific documents to use, ONLY use those documents\n3. If the user specified format requirements, follow them exactly\n\nAssistant: I'll combine information from the documents with my knowledge to give you the most helpful answer."
            
            # Try to process with the appropriate model
            try:
                for chunk in llm_client.generate_streaming(full_prompt, callback=update_response_callback):
                    response_chunks.append(chunk)
                
                # Combine chunks for the final response
                response = "".join(response_chunks)
                
                # Use CallAfter to update UI from the thread
                wx.CallAfter(self.handle_edited_response, response)
                
            except Exception as model_error:
                error_msg = f"Error processing with selected model: {str(model_error)}"
                log_message(error_msg, True)
                
                # Try a fallback approach if necessary
                wx.CallAfter(self.handle_edit_error, error_msg)
                
        except Exception as e:
            error_msg = f"Error processing edited message: {str(e)}"
            log_message(error_msg, True)
            log_message(traceback.format_exc(), True)
            wx.CallAfter(self.handle_edit_error, error_msg)
    
    def handle_edited_response(self, response):
        """Handle the response from the language model after an edit"""
        try:
            # Handle AIMessage objects from LangChain
            if hasattr(response, 'content') and callable(getattr(response, 'content', None)):
                # This is for older versions of langchain
                response = response.content()
            elif hasattr(response, 'content') and not callable(getattr(response, 'content', None)):
                # This is for newer versions of langchain
                response = response.content
                
            # Only append to chat if it's not already displayed via streaming
            already_streamed = (hasattr(self, 'current_streaming_response') and 
                               self.current_streaming_response is not None and 
                               self.current_streaming_response != "")
            
            if not already_streamed:
                # No streaming happened, so we need to add the full response
                self.append_to_chat(response, "Assistant")
                
            # Reset streaming state regardless
            self.current_streaming_response = None
            
            # Add to conversation history
            self.conversation_history.append({"role": "assistant", "content": response})
            
            # Re-enable input and update status
            self.user_input.Enable()
            self.SetStatusText("Message edited successfully")
            
            # Log completion of edit
            log_message("Edited message response handled successfully")
            
        except Exception as e:
            error_msg = f"Error handling edited response: {str(e)}"
            log_message(error_msg, True)
            log_message(traceback.format_exc(), True)
            self.handle_edit_error(error_msg)
    
    def handle_edit_error(self, error_msg):
        """Handle errors during the edit process"""
        # Re-enable input
        self.user_input.Enable()
        # Update status
        self.SetStatusText(f"Edit error: {error_msg}")
        # Log the error
        log_message(f"Edit error: {error_msg}", True)
    
    def rebuild_message_positions(self):
        try:
            self.message_positions = []
            current_position = 0
            
            # Get the text of the chat display
            text = self.chat_display.GetValue()
            lines = text.split('\n')
            
            # Rebuild positions based on message markers in text
            for i, line in enumerate(lines):
                # Check if this line starts a message (contains "You: " or "Assistant: ")
                if line.startswith("You: ") or line.startswith("Assistant: "):
                    # Calculate position in characters
                    position = sum(len(lines[j]) + 1 for j in range(i))
                    self.message_positions.append(position)
            
            log_message(f"Rebuilt message positions: {len(self.message_positions)} found")
        except Exception as e:
            log_message(f"Error rebuilding message positions: {str(e)}", True)
            log_message(traceback.format_exc(), True)

    def edit_conversation_history(self, event):
        try:
            # Create a dialog to edit conversation history
            dialog = ConversationHistoryDialog(self, self.conversation_history)
            if dialog.ShowModal() == wx.ID_OK:
                # Update conversation history
                self.conversation_history = dialog.get_updated_history()
                
                # Update chat display
                self.chat_display.Clear()
                for msg in self.conversation_history:
                    sender = "You" if msg["role"] == "user" else "Assistant"
                    self.append_to_chat(msg["content"], sender)
                
                log_message("Conversation history updated")
                self.SetStatusText("Conversation history updated")
            
            dialog.Destroy()
        except Exception as e:
            error_msg = f"Error editing conversation history: {str(e)}"
            log_message(error_msg, True)
            log_message(traceback.format_exc(), True)
            self.SetStatusText(error_msg)
    
    def on_send_message(self, event):
        try:
            user_message = self.user_input.GetValue().strip()
            
            if not user_message:
                return
            
            log_message(f"Sending user message: {user_message[:50]}...")
            
            # Clear input
            self.user_input.Clear()
            
            # Add to chat display
            self.append_to_chat(user_message, "You")
            
            # Add to conversation history
            self.conversation_history.append({"role": "user", "content": user_message})
            
            # Disable input during processing
            self.user_input.Disable()
            self.SetStatusText("Processing...")
            
            # Process in a thread and handle the response
            def process_and_handle_response():
                try:
                    response = self.process_message(user_message)
                    # Use CallAfter to update UI from the thread
                    wx.CallAfter(self.handle_response, response)
                except Exception as e:
                    error_msg = f"Error processing message: {str(e)}"
                    log_message(error_msg, True)
                    log_message(traceback.format_exc(), True)
                    wx.CallAfter(self.handle_response, f"Error: {error_msg}")
            
            # Start the processing thread
            threading.Thread(target=process_and_handle_response, daemon=True).start()
        except Exception as e:
            error_msg = f"Error sending message: {str(e)}"
            log_message(error_msg, True)
            log_message(traceback.format_exc(), True)
            self.SetStatusText(error_msg)
            self.user_input.Enable()

    def on_stream_event(self, event):
        """Handle streaming chunks, including those from edited messages"""
        try:
            # Append the chunk to the chat display
            self.append_streaming_chunk(event.text)
            
            # Add to the current streaming response
            # Add to the current streaming response
            if not hasattr(self, 'current_streaming_response') or self.current_streaming_response is None:
                self.current_streaming_response = ""
            self.current_streaming_response += event.text
                
            # Ensure UI is updated immediately
            wx.GetApp().Yield()
        except Exception as e:
            log_message(f"Error handling stream event: {str(e)}", True)
            log_message(traceback.format_exc(), True)
    
    def append_to_chat(self, message, sender):
        """Append a message to the chat display with clear visual separation and distinction"""
        try:
            # Handle AIMessage objects from LangChain
            if hasattr(message, 'content') and callable(getattr(message, 'content', None)):
                message = message.content()
            elif hasattr(message, 'content') and not callable(getattr(message, 'content', None)):
                message = message.content

            # Add extra spacing between messages
            current_position = len(self.chat_display.GetValue())
            if current_position > 0 and not self.chat_display.GetValue().endswith("\n\n"):
                self.chat_display.AppendText("\n\n")
                current_position += 2
            elif current_position > 0:
                self.chat_display.AppendText("\n")
                current_position += 1

            # Add sender label on its own line, bold and colored
            sender_label = f"{sender}:\n"
            self.chat_display.AppendText(sender_label)
            end_pos = len(self.chat_display.GetValue())
            if sender == "You":
                # User: blue background, bold
                self.chat_display.SetStyle(current_position, end_pos, wx.TextAttr(wx.BLACK, wx.Colour(220, 235, 255), wx.Font(wx.NORMAL_FONT.GetPointSize(), wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD)))
            else:
                # Assistant: light yellow background, bold
                self.chat_display.SetStyle(current_position, end_pos, wx.TextAttr(wx.BLACK, wx.Colour(255, 255, 220), wx.Font(wx.NORMAL_FONT.GetPointSize(), wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD)))
            current_position = end_pos

            # Add the message text, with normal weight but colored background
            self.chat_display.AppendText(str(message))
            end_pos = len(self.chat_display.GetValue())
            if sender == "You":
                self.chat_display.SetStyle(current_position, end_pos, wx.TextAttr(wx.BLACK, wx.Colour(220, 235, 255)))
            else:
                self.chat_display.SetStyle(current_position, end_pos, wx.TextAttr(wx.BLACK, wx.Colour(255, 255, 220)))

            # Store the position of this message for editing purposes
            self.message_positions.append(current_position)
            self.chat_display.ShowPosition(self.chat_display.GetLastPosition())
        except Exception as e:
            log_message(f"Error appending to chat: {str(e)}", True)

    def append_streaming_chunk(self, chunk):
        """Append a streaming chunk to the chat display, buffering until a full sentence or paragraph is ready, with clear visual separation for assistant messages"""
        try:
            if hasattr(chunk, 'content') and callable(getattr(chunk, 'content', None)):
                chunk = chunk.content()
            elif hasattr(chunk, 'content') and not callable(getattr(chunk, 'content', None)):
                chunk = chunk.content
            chunk = str(chunk)

            if not hasattr(self, '_stream_buffer') or self._stream_buffer is None:
                self._stream_buffer = ''
            self._stream_buffer += chunk

            import re
            sentence_end_re = re.compile(r'([.!?\n]+)')
            flush_pos = 0
            for match in sentence_end_re.finditer(self._stream_buffer):
                flush_pos = match.end()
            if flush_pos > 0:
                to_flush = self._stream_buffer[:flush_pos]
                self._stream_buffer = self._stream_buffer[flush_pos:]
            else:
                to_flush = ''

            if to_flush:
                # If this is the first chunk, add a new message with clear separation
                if not hasattr(self, 'current_streaming_response') or self.current_streaming_response is None or self.current_streaming_response == "":
                    if not hasattr(self, 'current_streaming_response'):
                        self.current_streaming_response = ""
                    current_position = len(self.chat_display.GetValue())
                    if current_position > 0 and not self.chat_display.GetValue().endswith("\n\n"):
                        self.chat_display.AppendText("\n\n")
                    elif current_position > 0:
                        self.chat_display.AppendText("\n")
                    # Add Assistant label, bold and colored
                    sender_label = "Assistant:\n"
                    self.chat_display.AppendText(sender_label)
                    end_pos = len(self.chat_display.GetValue())
                    self.chat_display.SetStyle(current_position, end_pos, wx.TextAttr(wx.BLACK, wx.Colour(255, 255, 220), wx.Font(wx.NORMAL_FONT.GetPointSize(), wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD)))
                    current_position = end_pos
                    self.message_positions.append(current_position)
                # Append the new chunk, with assistant background color
                start_pos = len(self.chat_display.GetValue())
                self.chat_display.AppendText(to_flush)
                end_pos = len(self.chat_display.GetValue())
                self.chat_display.SetStyle(start_pos, end_pos, wx.TextAttr(wx.BLACK, wx.Colour(255, 255, 220)))
                self.chat_display.ShowPosition(self.chat_display.GetLastPosition())
                wx.GetApp().Yield()
        except Exception as e:
            log_message(f"Error appending streaming chunk: {str(e)}", True)
            log_message(traceback.format_exc(), True)

    def get_llm_client(self):
        """Get the LLM client based on the selected model"""
        try:
            # Get the selected model from combobox
            model_name = self.model_choice.GetStringSelection()
            
            # Get model config from the config
            model_config = None
            model_key = None
            for key, config in self.config.get("models", {}).items():
                if config.get("name") == model_name:
                    model_config = config
                    model_key = key
                    break
            
            if not model_config:
                log_message(f"No configuration found for model: {model_name}", True)
                return None
            
            # Get the API key from environment
            api_key_env = model_config.get("api_key_env")
            api_key = os.environ.get(api_key_env) if api_key_env else None
            
            # Get the model ID
            model_id = model_config.get("model_name", "")
            
            if not api_key:
                log_message(f"API key environment variable {api_key_env} not set", True)
                return None
            
            # Create the appropriate client with token profile
            token_profile = self.get_current_token_profile()
            client_class = LLMClient(api_key, model_id, model_key=model_key, token_profile=token_profile)
            return client_class
            
        except Exception as e:
            log_message(f"Error getting LLM client: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return None
            
    def process_message(self, user_message):
        """Process a user message and generate a response using UNIVERSAL ADVANCED PIPELINE with long-form writing"""
        try:
            # Get LLM client instance
            llm_client = self.get_llm_client()
            if not llm_client:
                return "Error: Could not initialize language model. Please check your configuration."

            # Define a callback function for streaming updates
            def update_response_callback(chunk):
                # Post event to main thread for UI update
                evt = StreamEvent(text=chunk)
                wx.PostEvent(self, evt)

            # UNIVERSAL ADVANCED PIPELINE - ALWAYS INCORPORATE USER'S SYSTEM PROMPT
            log_message("Starting UNIVERSAL ADVANCED PIPELINE processing with user system prompt integration")
            
            # Get user's system prompt - this is CRITICAL and must be used in ALL scenarios
            user_system_prompt = self.config.get("system_prompt", "You are a helpful RAG assistant.")
            log_message(f"[RAG] Using user system prompt: {user_system_prompt[:100]}...")
            
            # Always use RAG if available, otherwise fallback to direct query
            if hasattr(self, 'rag_toggle') and self.rag_toggle.GetValue() and self.neo4j_manager:
                try:
                    # UNIVERSAL PIPELINE: Advanced long-form writing with outline generation
                    log_message("Using UNIVERSAL ADVANCED PIPELINE with long-form writing capabilities")
                    
                    # Get selected document IDs for filtering
                    selected_doc_ids = get_selected_document_ids(self)
                    log_message(f"[RAG] Using document filtering with selected IDs: {selected_doc_ids}")
                    
                    # Get best chunks with advanced reranking and document filtering
                    chunks = get_best_chunks_with_reranking(self.neo4j_manager, user_message, max_chunks=1000, selected_doc_ids=selected_doc_ids)
                    
                    if not chunks:
                        if not selected_doc_ids:
                            return "No documents are currently selected. Please select one or more documents from the document list before asking questions."
                        else:
                            return "I couldn't find any relevant information in the selected documents for your query. Please try a different question or select different documents."
                    
                    # UNIVERSAL PIPELINE: Advanced long-form writing with outline generation
                    log_message("[RAG] Starting advanced long-form writing pipeline")
                    
                    # Get document summaries for outline generation (only for selected documents)
                    summaries = get_all_summaries(self.neo4j_manager, llm_client, selected_doc_ids)
                    
                    # Build outline context from summaries and chunks
                    outline_context_parts = []
                    log_message(f"[RAG] Building outline context from {len(summaries)} selected document summaries")
                    for title, summary in summaries.items():
                        outline_context_parts.append(f"Document: {title}\nSummary: {summary}")
                        log_message(f"[RAG] Added summary for document: {title}")
                    
                    outline_context = "\n\n".join(outline_context_parts)
                    
                    # Add chunk content to outline context
                    token_profile = self.get_current_token_profile()
                    chunk_context = build_adaptive_context(chunks, user_message, token_profile["input_budget"], reserve=token_profile["reserve"])
                    full_outline_context = f"{outline_context}\n\nDetailed Information:\n{chunk_context}"
                    
                    log_message(f"[RAG] Built outline context from {len(chunks)} reranked chunks")
                    
                    # Log the exact context being sent to AI
                    log_message(f"[CONTEXT_WINDOW] ===== EXACT CONTENT SENT TO AI =====")
                    log_message(f"[CONTEXT_WINDOW] {full_outline_context}")
                    log_message(f"[CONTEXT_WINDOW] ===== END CONTENT SENT TO AI =====")
                    
                    # UNIVERSAL RAG RESPONSE - NO WORD ANALYSIS, NO CONDITIONAL LOGIC, JUST FOLLOW USER'S REQUEST
                    log_message("[RAG] Using direct response approach - no word analysis, no conditional logic")
                    
                    # Get model for direct response
                    model = llm_client.get_model()
                    if not model:
                        return "Language model is not available. Please check your API configuration."
                    
                    # SINGLE UNIFIED PROMPT - NO ANALYSIS, NO DECISIONS, JUST FOLLOW USER'S REQUEST
                    unified_prompt = f"""
                    {user_system_prompt}
                    
                    USER'S SPECIFIC REQUEST:
                    {user_message}
                    
                    AVAILABLE DOCUMENT INFORMATION:
                    {full_outline_context}
                    
                    CRITICAL INSTRUCTIONS:
                    1. ALWAYS follow the user's specific request exactly as stated above
                    2. If the user specified specific documents to use, ONLY use those documents
                    3. If the user specified format requirements, follow them exactly
                    4. If the user specified length constraints, follow them exactly
                    5. If the user said "no conclusions" or "no summaries", do NOT add them
                    6. If the user said "only 4 parts", write exactly 4 parts
                    7. Cite relevant sources when appropriate
                    8. Stay focused on exactly what was asked
                    9. Do not add anything the user didn't request
                    10. Do not analyze or interpret what the user wants - just do exactly what they said
                    
                    Provide your response exactly as requested:
                    """
                    
                    # Generate response directly - NO ANALYSIS, NO CONDITIONAL LOGIC
                    response_result = model.invoke(unified_prompt)
                    if hasattr(response_result, 'content'):
                        response = response_result.content() if callable(response_result.content) else response_result.content
                    else:
                        response = str(response_result)
                    
                    return response
                    
                except Exception as e:
                    log_message(f"Error in UNIVERSAL ADVANCED PIPELINE processing: {str(e)}", True)
                    # Fallback to direct query - ALWAYS USE USER'S SYSTEM PROMPT AND USER PROMPT
                    self.current_streaming_response = ""
                    full_prompt = f"{user_system_prompt}\n\nUSER'S SPECIFIC REQUEST:\n{user_message}\n\nCRITICAL INSTRUCTIONS:\n1. ALWAYS follow the user's specific request exactly as stated above\n2. If the user specified specific documents to use, ONLY use those documents\n3. If the user specified format requirements, follow them exactly\n\nAssistant: I'll combine information from the documents with my knowledge to give you the most helpful answer."
                    response_chunks = []
                    for chunk in llm_client.generate_streaming(full_prompt, callback=update_response_callback):
                        response_chunks.append(chunk)
                    response = "".join(response_chunks)
                    return response
            else:
                # UNIVERSAL PIPELINE: Fallback to direct query when RAG is not available
                log_message("RAG not available, using UNIVERSAL PIPELINE fallback")
                
                # Get selected documents for fallback
                selected_docs = []
                for child in self.doc_panel.GetChildren():
                    for grandchild in child.GetChildren():
                        if isinstance(grandchild, wx.CheckBox) and grandchild.GetValue():
                            filename = grandchild.GetLabel()
                            if filename in self.documents:
                                content = self.documents[filename]
                                # Get priority and sort accordingly
                                priority = self.document_priorities.get(filename, "Medium")
                                priority_value = {"High": 3, "Medium": 2, "Low": 1}.get(priority, 2)
                                selected_docs.append((filename, content, priority_value))
                
                # Sort docs by priority (highest first)
                selected_docs.sort(key=lambda x: x[2], reverse=True)
                
                # Build document context
                doc_context = ""
                if selected_docs:
                    doc_context = "Here are the relevant documents:\n\n"
                    for filename, content, _ in selected_docs:
                        doc_context += f"[{filename}]\n{content}\n\n"
                
                # Build full prompt - ALWAYS USE USER'S SYSTEM PROMPT AND USER PROMPT
                full_prompt = f"{user_system_prompt}\n\n{doc_context}USER'S SPECIFIC REQUEST:\n{user_message}\n\nCRITICAL INSTRUCTIONS:\n1. ALWAYS follow the user's specific request exactly as stated above\n2. If the user specified specific documents to use, ONLY use those documents\n3. If the user specified format requirements, follow them exactly\n\nAssistant: I'll combine information from the documents with my knowledge to give you the most helpful answer."
                
                # Initialize streaming response
                self.current_streaming_response = ""
                
                # Use streaming response with callback
                response_chunks = []
                for chunk in llm_client.generate_streaming(full_prompt, callback=update_response_callback):
                    response_chunks.append(chunk)
                    
                response = "".join(response_chunks)
            
            return response
        except Exception as e:
            log_message(f"Error processing message: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            return f"Error: {str(e)}"

    def handle_response(self, response):
        """Handle the response from the language model"""
        try:
            # Handle AIMessage objects from LangChain
            original_response = response
            if hasattr(response, 'content') and callable(getattr(response, 'content', None)):
                # This is for older versions of langchain
                response = response.content()
            elif hasattr(response, 'content') and not callable(getattr(response, 'content', None)):
                # This is for newer versions of langchain
                response = response.content
                
            # Only append to chat if it's not a streaming response
            if not hasattr(self, 'current_streaming_response') or self.current_streaming_response is None:
                self.append_to_chat(response, "Assistant")
            else:
                # Reset streaming state
                self.current_streaming_response = None
            
            # Add to conversation history - preserve the original structure if it was an AIMessage
            if hasattr(original_response, 'content'):
                self.conversation_history.append({"role": "assistant", "content": response})
            else:
                self.conversation_history.append({"role": "assistant", "content": original_response})
            
            # Re-enable input and update status
            self.user_input.Enable()
            self.SetStatusText("Ready")
        except Exception as e:
            log_message(f"Error handling response: {str(e)}", True)
            self.user_input.Enable()
            self.SetStatusText(f"Error: {str(e)}")

    def on_show_database_documents(self, event):
        """Show documents in the database with scrollbar and document counter"""
        try:
            if not self.db_initialized or not self.neo4j_manager:
                wx.MessageBox("Database not initialized", "Error", wx.OK | wx.ICON_ERROR)
                return
            
            # Create a custom dialog with scrollbar
            dialog = wx.Dialog(self, title="Database Documents", size=(600, 500))
            dialog.SetMinSize((500, 400))
            
            # Main sizer
            main_sizer = wx.BoxSizer(wx.VERTICAL)
            
            # Header with database info
            header_text = wx.StaticText(dialog, label=f"Database: {self.current_pair_name}")
            header_font = header_text.GetFont()
            header_font.SetWeight(wx.FONTWEIGHT_BOLD)
            header_text.SetFont(header_font)
            main_sizer.Add(header_text, 0, wx.ALL, 10)
            
            # Create scrolled window for content
            scrolled = wx.ScrolledWindow(dialog, style=wx.VSCROLL | wx.HSCROLL)
            scrolled.SetScrollRate(20, 20)
            
            # Content sizer
            content_sizer = wx.BoxSizer(wx.VERTICAL)
            
            # Vector Database Section
            vector_section = wx.StaticText(scrolled, label="Vector Database Documents:")
            vector_font = vector_section.GetFont()
            vector_font.SetWeight(wx.FONTWEIGHT_BOLD)
            vector_section.SetFont(vector_font)
            content_sizer.Add(vector_section, 0, wx.ALL, 5)
            
            vector_docs = []
            try:
                if hasattr(self.neo4j_manager, 'vector_store') and self.neo4j_manager.vector_store:
                    vector_docs = ["Vector store documents available"]
            except Exception as e:
                vector_docs = [f"Error accessing vector store: {str(e)}"]
            
            for doc in vector_docs:
                doc_text = wx.StaticText(scrolled, label=f"• {doc}")
                content_sizer.Add(doc_text, 0, wx.LEFT | wx.RIGHT, 20)
            
            content_sizer.AddSpacer(10)
            
            # Neo4j Database Section with counter
            neo4j_section = wx.StaticText(scrolled, label="Neo4j Graph Database Documents:")
            neo4j_font = neo4j_section.GetFont()
            neo4j_font.SetWeight(wx.FONTWEIGHT_BOLD)
            neo4j_section.SetFont(neo4j_font)
            content_sizer.Add(neo4j_section, 0, wx.ALL, 5)
            
            neo4j_docs = []
            try:
                neo4j_doc_tuples = self.neo4j_manager.get_document_list(self.db_name)
                for doc_tuple in neo4j_doc_tuples:
                    if isinstance(doc_tuple, tuple) and len(doc_tuple) >= 2:
                        doc_id, title = doc_tuple[0], doc_tuple[1]
                        neo4j_docs.append(f"ID: {doc_id} - Title: {title}")
                    else:
                        neo4j_docs.append(str(doc_tuple))
            except Exception as e:
                neo4j_docs = [f"Error accessing Neo4j: {str(e)}"]
            
            # Document counter for Neo4j only
            counter_text = wx.StaticText(scrolled, label=f"Total Neo4j Documents: {len(neo4j_docs)}")
            counter_font = counter_text.GetFont()
            counter_font.SetPointSize(10)
            counter_text.SetFont(counter_font)
            content_sizer.Add(counter_text, 0, wx.LEFT | wx.RIGHT, 20)
            content_sizer.AddSpacer(5)
            
            if neo4j_docs:
                for doc in neo4j_docs:
                    doc_text = wx.StaticText(scrolled, label=f"• {doc}")
                    content_sizer.Add(doc_text, 0, wx.LEFT | wx.RIGHT, 20)
            else:
                no_docs_text = wx.StaticText(scrolled, label="• No documents found")
                content_sizer.Add(no_docs_text, 0, wx.LEFT | wx.RIGHT, 20)
            
            # Set the content sizer for the scrolled window
            scrolled.SetSizer(content_sizer)
            
            # Add scrolled window to main sizer
            main_sizer.Add(scrolled, 1, wx.EXPAND | wx.ALL, 10)
            
            # Close button
            close_btn = wx.Button(dialog, wx.ID_CLOSE, "Close")
            main_sizer.Add(close_btn, 0, wx.ALIGN_CENTER | wx.ALL, 10)
            
            # Set the main sizer
            dialog.SetSizer(main_sizer)
            
            # Show the dialog
            dialog.ShowModal()
            dialog.Destroy()
                
        except Exception as e:
            log_message(f"Error showing database documents: {str(e)}", True)
            wx.MessageBox(f"Error showing database documents: {str(e)}", "Error", wx.OK | wx.ICON_ERROR)
    
    def on_manage_database_pairs(self, event):
        """Open database pair management dialog"""
        try:
            # Save current pair data before opening dialog
            self.save_current_pair_data()
            
            # Create and show dialog
            dialog = DatabasePairManagementDialog(self, self.database_pairs, self.current_pair_name)
            result = dialog.ShowModal()
            
            if result == wx.ID_OK:
                action, pair_name = dialog.get_result()
                if action == "switch":
                    self.switch_database_pair(pair_name)
            
            # Update the database pairs from dialog
            self.database_pairs = dialog.database_pairs
            self.save_database_pairs_config()
            
            dialog.Destroy()
            
        except Exception as e:
            log_message(f"Error managing database pairs: {str(e)}", True)
            wx.MessageBox(f"Error managing database pairs: {str(e)}", "Error", wx.OK | wx.ICON_ERROR)

    def on_delete_everything_from_neo4j(self, event):
        """Delete EVERYTHING from ALL Neo4j databases (irreversible)"""
        try:
            if not self.neo4j_manager or not self.neo4j_manager.connected:
                wx.MessageBox(
                    "Not connected to Neo4j database. Please ensure the database is running.",
                    "Connection Error",
                    wx.OK | wx.ICON_ERROR
                )
                return
            confirm = wx.MessageBox(
                "Are you ABSOLUTELY SURE you want to DELETE EVERYTHING from ALL Neo4j databases?\n\n" +
                "This will remove ALL nodes, relationships, constraints, and indexes, including ALL documents, knowledge graph, and any other data.\n\n" +
                "This action CANNOT be undone!\n\nContinue?",
                "Confirm FULL Neo4j Deletion",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING
            )
            if confirm != wx.YES:
                return
            # Run the full factory reset
            success = self.neo4j_manager.delete_everything()
            if success:
                wx.MessageBox(
                    "ALL data, constraints, and indexes have been deleted from the Neo4j database!\n\nYou may need to restart the app.",
                    "Neo4j FULL FACTORY RESET Complete",
                    wx.OK | wx.ICON_INFORMATION
                )
                self.refresh_document_list()
            else:
                wx.MessageBox(
                    "Failed to delete EVERYTHING from Neo4j. Please check the logs for details.",
                    "Deletion Failed",
                    wx.OK | wx.ICON_ERROR
                )
        except Exception as e:
            log_message(f"Error deleting EVERYTHING from Neo4j: {str(e)}", True)
            wx.MessageBox(
                f"Error deleting EVERYTHING from Neo4j: {str(e)}",
                "Deletion Error",
                wx.OK | wx.ICON_ERROR
            )


# Dialog for editing conversation history
class ConversationHistoryDialog(wx.Dialog):
    def __init__(self, parent, conversation_history):
        super(ConversationHistoryDialog, self).__init__(
            parent, title="Edit Conversation History", size=(800, 600)
        )
        
        self.conversation_history = conversation_history.copy()
        
        # Create main sizer
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Instructions
        instructions = wx.StaticText(self, label="Edit or delete conversation messages:")
        main_sizer.Add(instructions, 0, wx.ALL, 10)
        
        # Create a scrolled panel for the messages
        self.panel = scrolled.ScrolledPanel(self)
        self.panel.SetAutoLayout(True)
        self.panel.SetupScrolling()
        
        self.panel_sizer = wx.BoxSizer(wx.VERTICAL)
        self.message_editors = []
        
        # Add each message to the panel
        for i, msg in enumerate(self.conversation_history):
            self.add_message_editor(i, msg)
        
        self.panel.SetSizer(self.panel_sizer)
        main_sizer.Add(self.panel, 1, wx.EXPAND | wx.ALL, 10)
        
        # Buttons
        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        
        ok_button = wx.Button(self, wx.ID_OK, "Save Changes")
        cancel_button = wx.Button(self, wx.ID_CANCEL, "Cancel")
        
        button_sizer.Add(ok_button, 0, wx.ALL, 5)
        button_sizer.Add(cancel_button, 0, wx.ALL, 5)
        
        main_sizer.Add(button_sizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        
        self.SetSizer(main_sizer)
        self.Centre()
    
    def add_message_editor(self, index, message):
        # Create a panel for this message
        msg_panel = wx.Panel(self.panel)
        msg_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Role selection
        role_sizer = wx.BoxSizer(wx.HORIZONTAL)
        role_label = wx.StaticText(msg_panel, label="Role:")
        role_choices = ["user", "assistant"]
        role_choice = wx.Choice(msg_panel, choices=["User", "Assistant"])
        role_choice.SetSelection(0 if message["role"] == "user" else 1)
        
        role_sizer.Add(role_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        role_sizer.Add(role_choice, 0)
        
        # Delete button
        delete_btn = wx.Button(msg_panel, label="Delete")
        delete_btn.index = index  # Store the index
        delete_btn.Bind(wx.EVT_BUTTON, self.on_delete_message)
        
        role_sizer.Add(delete_btn, 0, wx.LEFT, 10)
        
        msg_sizer.Add(role_sizer, 0, wx.EXPAND | wx.ALL, 5)
        
        # Message content
        content_label = wx.StaticText(msg_panel, label="Content:")
        msg_sizer.Add(content_label, 0, wx.ALL, 5)
        
        content_text = wx.TextCtrl(msg_panel, value=message["content"], style=wx.TE_MULTILINE)
        msg_sizer.Add(content_text, 0, wx.EXPAND | wx.ALL, 5)
        
        msg_panel.SetSizer(msg_sizer)
        self.panel_sizer.Add(msg_panel, 0, wx.EXPAND | wx.ALL | wx.BOTTOM, 10)
        
        # Add separator line
        line = wx.StaticLine(self.panel, style=wx.LI_HORIZONTAL)
        self.panel_sizer.Add(line, 0, wx.EXPAND | wx.ALL, 5)
        
        # Store references to UI elements
        self.message_editors.append({
            "panel": msg_panel,
            "role": role_choice,
            "content": content_text,
            "index": index
        })
    
    def on_delete_message(self, event):
        # Get the index from the button that triggered the event
        index = event.GetEventObject().index
        
        # Find the corresponding editor
        editor = None
        for ed in self.message_editors:
            if ed["index"] == index:
                editor = ed
                break
        
        if editor:
            # Remove the panel and its separator line from the sizer
            self.panel_sizer.Remove(editor["panel"])
            editor["panel"].Destroy()
            
            # Get the index of the editor in the list
            list_index = self.message_editors.index(editor)
            
            # If not the last item, remove the separator line
            if list_index < len(self.message_editors) - 1:
                # The separator line is right after the panel
                next_item = self.panel_sizer.GetItem(list_index * 2 + 1).GetWindow()
                if next_item:
                    self.panel_sizer.Remove(next_item)
                    next_item.Destroy()
            
            # Remove from our list
            self.message_editors.remove(editor)
            
            # Update the UI
            self.panel.Layout()
            self.panel.SetupScrolling()
    
    def get_updated_history(self):
        # Create a new history from the current state of editors
        updated_history = []
        
        for editor in self.message_editors:
            role = "user" if editor["role"].GetSelection() == 0 else "assistant"
            content = editor["content"].GetValue()
            
            updated_history.append({
                "role": role,
                "content": content
            })
        
        return updated_history

# Set up basic error logging
def setup_error_logging():
    try:
        base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        log_path = os.path.join(base_dir, "error_log.txt")
        
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"Application starting at {os.path.abspath(sys.argv[0])}\n")
        
        log_message(f"Application starting. Errors will be logged to {log_path}")
        return log_path
    except Exception as e:
        print(f"Error setting up logging: {str(e)}")
        return None

def load_config():
    """Load configuration from config.json file"""
    try:
        config_path = os.path.join(APP_PATH, "config.json")
        if os.path.exists(config_path):
            with open(config_path, 'r') as f:
                config = json.load(f)
            log_message("Configuration loaded successfully")
            return config
        else:
            log_message("Configuration file not found, using default configuration", True)
            return None
    except Exception as e:
        log_message(f"Error loading configuration: {str(e)}", True)
        return None

def create_default_config():
    """Create default configuration"""
    try:
        default_config = {
            "models": {
                "azure": {
                    "name": "Azure OpenAI",
                    "api_key_env": "AZURE_OPENAI_API_KEY",
                    "api_base_env": "AZURE_OPENAI_ENDPOINT",
                    "api_version": "2024-07-18",
                    "deployment_name": "gpt-4o-mini",
                    "model_name": "gpt-4o-mini"
                },
                "anthropic": {
                    "name": "Anthropic Claude",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "model_name": "claude-3-7-sonnet-20250219"
                },
                "gemini": {
                    "name": "Google Gemini-2.0-Flash",
                    "api_key_env": "GOOGLE_API_KEY",
                    "model_name": "gemini-2.0-flash"
                },
            },
            "default_model": "azure",
            "max_tokens": 8000,
            "system_prompt": "You are a helpful AI RAG assistant. Your goal is to help users with document analysis, question answering, and knowledge extraction using the provided documents and instructions."
        }
        
        # Save the default configuration
        config_path = os.path.join(APP_PATH, "config.json")
        with open(config_path, 'w') as f:
            json.dump(default_config, f, indent=2)
        
        log_message("Default configuration created and saved")
        return default_config
    except Exception as e:
        log_message(f"Error creating default configuration: {str(e)}", True)
        return {
            "models": {"openai": {"name": "OpenAI GPT-4", "api_key_env": "OPENAI_API_KEY", "model_name": "gpt-4"}},
            "default_model": "openai",
            "max_tokens": 8000,
            "system_prompt": "You are a helpful AI RAG assistant."
        }

def create_rag_chain(neo4j_manager, llm_client):
    """Create unified RAG chain with token-aware retrieval and adaptive context building"""
    try:
        # Check if the requirements are met
        if not LANGCHAIN_AVAILABLE:
            log_message("LangChain is not available, RAG chain cannot be created", True)
            return None
        
        if not neo4j_manager or not hasattr(neo4j_manager, 'connected') or not neo4j_manager.connected:
            log_message("Neo4j manager is not connected, RAG chain cannot be created", True)
            return None
            
        # Import necessary langchain components
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.output_parsers import StrOutputParser
        from langchain_openai import AzureChatOpenAI
        
        # Get system prompt from config
        config_path = os.path.join(get_app_path(), "config.json")
        try:
            with open(config_path, 'r') as f:
                config = json.load(f)
        except Exception as e:
            log_message(f"Error loading config: {str(e)}", True)
            config = {}
        
        # Get base system prompt
        system_prompt = config.get("system_prompt", 
            "You are a helpful AI RAG assistant. Your goal is to help users with document analysis, question answering, and knowledge extraction using the provided documents and instructions.")
        
        # Create prompt template with user's system prompt plus RAG-specific additions
        prompt = ChatPromptTemplate.from_template(f"""
        {system_prompt}
        
        USER'S SPECIFIC REQUEST:
        {{query}}
        
        RAG-SPECIFIC INSTRUCTIONS:
        Below are some relevant passages from documents that might help answer the user's question.
        The documents are connected in a knowledge graph, which provides additional context about the relationships.
        
        Relevant passages:
        {{context}}
        
        Knowledge graph relationships:
        {{graph_info}}
        
        CRITICAL INSTRUCTIONS:
        1. ALWAYS follow the user's specific request exactly as stated above
        2. Follow the user's system prompt rules above for knowledge usage (whether to use external knowledge or only document information).
        3. If the user specified specific documents to use, ONLY use those documents
        4. If the user specified format requirements, follow them exactly
        5. Cite specific parts of the documents when appropriate by mentioning document titles.
        6. Leverage the connections between documents and entities to provide a more holistic view.
        """)
        
        # Define the unified RAG chain
        def unified_rag_chain(query):
            # Check connection
            if not neo4j_manager or not hasattr(neo4j_manager, 'connected') or not neo4j_manager.connected:
                return "Database connection is not available. Please try again later."
            
            try:
                # Always use token-aware retrieval with reranking
                log_message("Starting unified RAG processing with token-aware retrieval")
                
                # Get selected document IDs for filtering
                try:
                    app = wx.GetApp()
                    if app:
                        selected_doc_ids = get_selected_document_ids(app)
                    else:
                        selected_doc_ids = set()
                except:
                    selected_doc_ids = set()
                
                log_message(f"[RAG CHAIN] Using document filtering with selected IDs: {selected_doc_ids}")
                
                # Get best chunks with reranking and document filtering
                chunks = get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000, selected_doc_ids=selected_doc_ids)
                
                if not chunks:
                    if not selected_doc_ids:
                        return "No documents are currently selected. Please select one or more documents from the document list before asking questions."
                    else:
                        return "I couldn't find any relevant information in the selected documents for your query. Please try a different question or select different documents."
                
                # Build adaptive context based on token limits
                token_profile = self.get_current_token_profile()
                log_message(f"[CONTEXT] Mode={self.token_mode} input={token_profile['input_budget']:,} reserve={token_profile['reserve']:,} -> chunk_budget={token_profile['input_budget'] - token_profile['reserve']:,}; output={token_profile['output_budget']:,}")
                context = build_adaptive_context(chunks, query, token_profile["input_budget"], reserve=token_profile["reserve"])
                
                # Get document relationships from the graph (only for selected documents)
                graph_info_parts = []
                doc_ids = [doc.metadata.get("document_id", "unknown") for doc in chunks]
                
                with neo4j_manager.driver.session() as session:
                    # Look for direct document relationships
                    for doc_id in doc_ids:
                        result = session.run("""
                        MATCH (d:Document {document_id: $doc_id})-[r]-(other)
                        WHERE other:Document
                        RETURN d.title AS title, type(r) AS relation, other.title AS other_title
                        LIMIT 5
                        """, doc_id=doc_id)
                        
                        for record in result:
                            graph_info_parts.append(
                                f"Document '{record['title']}' {record['relation']} '{record['other_title']}'"
                            )
                    
                    # Look for entities in the documents and their relationships
                    for doc_id in doc_ids:
                        result = session.run("""
                        MATCH (d:Document {document_id: $doc_id})-[:CONTAINS]->(e)
                        RETURN d.title AS doc_title, labels(e)[0] AS entity_type, e.id AS entity_id, e.name AS entity_name
                        LIMIT 10
                        """, doc_id=doc_id)
                        
                        for record in result:
                            entity_name = record['entity_name'] if record['entity_name'] else record['entity_id']
                            graph_info_parts.append(
                                f"Document '{record['doc_title']}' contains {record['entity_type']} '{entity_name}'"
                            )
                        
                        # Find relationships between entities
                        result = session.run("""
                        MATCH (d:Document {document_id: $doc_id})-[:CONTAINS]->(e1)-[r]->(e2)<-[:CONTAINS]-(d)
                        RETURN labels(e1)[0] AS type1, e1.name AS name1, e1.id AS id1, 
                               type(r) AS relation,
                               labels(e2)[0] AS type2, e2.name AS name2, e2.id AS id2
                        LIMIT 10
                        """, doc_id=doc_id)
                        
                        for record in result:
                            name1 = record['name1'] if record['name1'] else record['id1']
                            name2 = record['name2'] if record['name2'] else record['id2']
                            graph_info_parts.append(
                                f"{record['type1']} '{name1}' {record['relation']} {record['type2']} '{name2}'"
                            )
                
                # If no relationships found, extract key terms
                if not graph_info_parts:
                    try:
                        import re
                        from collections import Counter
                        
                        # Get all document content
                        all_content = " ".join([doc.page_content for doc in chunks])
                        
                        # Remove stop words and extract key terms
                        stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'with', 'by', 'about', 'of'}
                        words = re.findall(r'\b\w+\b', all_content.lower())
                        key_terms = [w for w in words if w not in stop_words and len(w) > 3]
                        
                        # Get most common terms
                        term_counts = Counter(key_terms)
                        top_terms = term_counts.most_common(5)
                        
                        for term, count in top_terms:
                            graph_info_parts.append(f"Key term '{term}' appears {count} times in the documents")
                    except Exception as e:
                        log_message(f"Error extracting key terms: {str(e)}", True)
                
                graph_info = "\n".join(graph_info_parts) if graph_info_parts else "No explicit relationships found between documents."
                
                # Execute prompt with LLM
                model = llm_client.get_model()
                if model:
                    formatted_prompt = prompt.format(context=context, graph_info=graph_info, query=query)
                    response = model.invoke(formatted_prompt)
                    
                    # Convert AIMessage to string if needed
                    if hasattr(response, 'content'):
                        if callable(getattr(response, 'content', None)):
                            return response.content()
                        else:
                            return response.content
                    return response
                else:
                    return "Language model is not available. Please check your API configuration."
                    
            except Exception as e:
                error_msg = f"Error in unified RAG chain: {str(e)}"
                log_message(error_msg, True)
                return f"Error: {error_msg}"
                
        log_message("Unified RAG chain initialized successfully")
        return unified_rag_chain
    except Exception as e:
        log_message(f"Error creating unified RAG chain: {str(e)}", True)
        log_message(traceback.format_exc(), True)
        return None

# Add the LLMClient class back since it's still being referenced
class LLMClient:
    """Unified interface for different LLM providers"""
    
    def __init__(self, api_key, model_id, model_key=None, token_profile=None):
        self.api_key = api_key
        self.model_id = model_id
        self.model_key = model_key or "azure"  # Default to Azure OpenAI
        self.token_profile = token_profile or TOKEN_PROFILES[DEFAULT_TOKEN_MODE]
        self.client = None
        self.api_version = "2024-07-18"  # Default Azure OpenAI API version
        
        # Load config
        config_path = os.path.join(get_app_path(), "config.json")
        try:
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        except Exception as e:
            log_message(f"Error loading config: {str(e)}", True)
            self.config = {}
            
        self._initialize_client()
        
    def _initialize_client(self):
        """Initialize the appropriate client based on the model key"""
        try:
            # Get model configuration
            model_config = self.config.get("models", {}).get(self.model_key)
            if not model_config:
                log_message(f"{self.model_key} model configuration not found", True)
                return None

            if self.model_key == "azure":
                from openai import AzureOpenAI
                
                # Get Azure OpenAI configuration from environment
                api_base = os.environ.get(model_config.get("api_base_env", "AZURE_OPENAI_ENDPOINT"), "")
                if not api_base:
                    log_message("Azure OpenAI endpoint not set in environment variables", True)
                    return None
                
                # Use configuration from config.json
                self.api_version = model_config.get("api_version", self.api_version)
                self.deployment_name = model_config.get("deployment_name", self.model_id)
                
                self.client = AzureOpenAI(
                    api_key=self.api_key,
                    api_version=self.api_version,
                    azure_endpoint=api_base
                )
                log_message(f"Initialized Azure OpenAI client with deployment {self.deployment_name} and API version {self.api_version}")
            
            elif self.model_key == "openai":
                from openai import OpenAI
                
                self.client = OpenAI(
                    api_key=self.api_key
                )
                self.model_name = model_config.get("model_name", "gpt-4o-mini")
                log_message(f"Initialized OpenAI client with model {self.model_name}")
            
            else:
                log_message(f"Unsupported model provider: {self.model_key}", True)
                self.client = None
        except Exception as e:
            log_message(f"Error initializing LLM client: {str(e)}", True)
            log_message(traceback.format_exc(), True)
            self.client = None
            
    def get_model(self):
        """Get a unified model interface for langchain"""
        try:
            if not self.client:
                return None
                
            # Create the appropriate model based on the provider
            if self.model_key == "azure":
                try:
                    from langchain_openai import AzureChatOpenAI
                    return AzureChatOpenAI(
                        openai_api_key=self.api_key,
                        azure_endpoint=os.environ.get("AZURE_OPENAI_ENDPOINT", ""),
                        azure_deployment=self.deployment_name,
                        api_version=self.api_version,
                        temperature=0.7,
                        max_tokens=self.token_profile["output_budget"]
                    )
                except ImportError:
                    log_message("langchain_openai not installed. Installing required package...", True)
                    subprocess.check_call([sys.executable, "-m", "pip", "install", "langchain_openai"])
                    from langchain_openai import AzureChatOpenAI
                    return AzureChatOpenAI(
                        openai_api_key=self.api_key,
                        azure_endpoint=os.environ.get("AZURE_OPENAI_ENDPOINT", ""),
                        azure_deployment=self.deployment_name,
                        api_version=self.api_version,
                        temperature=0.7,
                        max_tokens=self.token_profile["output_budget"]
                    )
            elif self.model_key == "openai":
                try:
                    from langchain_openai import ChatOpenAI
                    return ChatOpenAI(
                        api_key=self.api_key,
                        model=self.model_name,
                        temperature=0.7,
                        max_tokens=self.token_profile["output_budget"]
                    )
                except ImportError:
                    log_message("langchain_openai not installed. Installing required package...", True)
                    subprocess.check_call([sys.executable, "-m", "pip", "install", "langchain_openai"])
                    from langchain_openai import ChatOpenAI
                    return ChatOpenAI(
                        api_key=self.api_key,
                        model=self.model_name,
                        temperature=0.7,
                        max_tokens=self.token_profile["output_budget"]
                    )
            elif self.model_key == "anthropic":
                try:
                    from langchain_anthropic import ChatAnthropic
                    return ChatAnthropic(
                        model=self.model_id,
                        anthropic_api_key=self.api_key,
                        temperature=0.7,
                        max_tokens=self.token_profile["output_budget"]
                    )
                except ImportError:
                    log_message("langchain_anthropic not installed. Installing required package...", True)
                    subprocess.check_call([sys.executable, "-m", "pip", "install", "langchain_anthropic", "anthropic"])
                    from langchain_anthropic import ChatAnthropic
                    return ChatAnthropic(
                        model=self.model_id,
                        anthropic_api_key=self.api_key,
                        temperature=0.7,
                        max_tokens=self.token_profile["output_budget"]
                    )
            elif self.model_key == "gemini":
                try:
                    # First check if the Google integration is available
                    log_message("Checking for langchain_google_genai integration...")
                    import importlib.util
                    if importlib.util.find_spec("langchain_google_genai") is None:
                        log_message("langchain_google_genai not found. Installing required packages...", True)
                        required_packages = [
                            "langchain_google_genai",
                            "google-generativeai>=0.3.0",
                            "google-api-python-client",
                            "google-api-core"
                        ]
                        # Install each package individually
                        for package in required_packages:
                            try:
                                log_message(f"Installing {package}...")
                                subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", package])
                                log_message(f"Successfully installed {package}")
                            except Exception as e:
                                log_message(f"Error installing {package}: {str(e)}", True)
                    
                    # Force reload of modules
                    if 'langchain_google_genai' in sys.modules:
                        del sys.modules['langchain_google_genai']
                    if 'google' in sys.modules:
                        del sys.modules['google']
                    if 'google.generativeai' in sys.modules:
                        del sys.modules['google.generativeai']
                    
                    # Try importing and creating the model
                    log_message("Importing langchain_google_genai...")
                    from langchain_google_genai import ChatGoogleGenerativeAI
                    log_message(f"Creating Google model with ID: {self.model_id}")
                    return ChatGoogleGenerativeAI(
                        model=self.model_id,
                        google_api_key=self.api_key,
                        temperature=0.7,
                        max_output_tokens=self.token_profile["output_budget"]
                    )
                except ImportError as e:
                    log_message(f"Error importing langchain_google_genai: {str(e)}", True)
                    log_message("Attempting alternative installation methods...", True)
                    try:
                        # Try direct pip install with system call
                        subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", 
                                             "langchain-google-genai", "google-generativeai"])
                        
                        # Import after installation
                        from langchain_google_genai import ChatGoogleGenerativeAI
                        return ChatGoogleGenerativeAI(
                            model=self.model_id,
                            google_api_key=self.api_key,
                            temperature=0.7,
                            max_output_tokens=self.token_profile["output_budget"]
                        )
                    except Exception as e2:
                        log_message(f"Failed to install and import langchain_google_genai: {str(e2)}", True)
                        raise ImportError(f"Could not setup Google Generative AI integration: {str(e2)}")
                except Exception as e:
                    log_message(f"Error creating Google Generative AI model: {str(e)}", True)
                    raise ValueError(f"Error creating Google model: {str(e)}")
            else:
                return None
        except Exception as e:
            log_message(f"Error creating langchain model: {str(e)}", True)
            return None
            
    @retry_with_backoff(max_retries=3, base_delay=1, max_delay=30, backoff_factor=2, jitter=True)
    def generate_streaming(self, prompt, callback=None):
        """Generate streaming response from the LLM"""
        try:
            if not self.client:
                raise ValueError("LLM client not initialized")
                
            # Handle different client types
            if self.model_key in ["azure", "openai"]:
                # Azure OpenAI or OpenAI streaming
                if self.model_key == "azure":
                    model = self.deployment_name
                else:
                    model = self.model_name
                
                response = self.client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    stream=True,
                    max_tokens=self.token_profile["output_budget"]
                )
                
                # Process the streaming response
                for chunk in response:
                    if chunk.choices and chunk.choices[0].delta.content:
                        content = chunk.choices[0].delta.content
                        if callback:
                            callback(content)
                        yield content
                        
            elif self.model_key == "anthropic":
                # Anthropic streaming
                try:
                    response = self.client.messages.create(
                        model=self.model_id,
                        max_tokens=self.token_profile["output_budget"],
                        messages=[{"role": "user", "content": prompt}],
                        stream=True
                    )
                    
                    # Process the streaming response
                    for chunk in response:
                        if chunk.type == 'content_block_delta' and hasattr(chunk, 'delta') and hasattr(chunk.delta, 'text'):
                            content = chunk.delta.text
                            if callback:
                                callback(content)
                            yield content
                except AttributeError as e:
                    # Anthropic API might have changed
                    log_message(f"Error with Anthropic streaming: {str(e)}. Trying alternative API...", True)
                    response = self.client.completions.create(
                        prompt=f"\n\nHuman: {prompt}\n\nAssistant:",
                        model=self.model_id,
                        max_tokens_to_sample=self.token_profile["output_budget"],
                        stream=True
                    )
                    for completion in response:
                        if hasattr(completion, 'completion'):
                            content = completion.completion
                            if callback:
                                callback(content)
                            yield content
                        
            elif self.model_key == "gemini":
                # First ensure the necessary packages are installed
                log_message("Ensuring Google packages are installed for streaming...")
                
                if not check_package_installed("google.generativeai"):
                    log_message("Google Generative AI package not found. Installing...", True)
                    try:
                        # Install the package
                        subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", 
                                             "google-generativeai>=0.3.0", 
                                             "google-api-python-client"])
                        
                        # Force reload of modules
                        if 'google' in sys.modules:
                            del sys.modules['google']
                        if 'google.generativeai' in sys.modules:
                            del sys.modules['google.generativeai']
                        
                        # Import the package
                        import google.generativeai as genai
                        genai.configure(api_key=self.api_key)
                        self.client = genai
                    except Exception as e:
                        error_msg = f"Failed to install Google packages: {str(e)}"
                        log_message(error_msg, True)
                        if callback:
                            callback(f"\n\nError: {error_msg}")
                        yield f"\n\nError: {error_msg}"
                        return
                
                # Try to use the client for streaming
                try:
                    # Log the model being used
                    log_message(f"Using Gemini model: {self.model_id}")
                    
                    # Create model instance
                    model = self.client.GenerativeModel(self.model_id)
                    
                    # Configure generation settings
                    generation_config = {
                        "temperature": 0.7,
                        "top_p": 0.95,
                        "top_k": 40,
                        "max_output_tokens": self.token_profile["output_budget"],
                    }
                    
                    # Generate content with streaming
                    response = model.generate_content(
                        prompt,
                        generation_config=generation_config,
                        stream=True
                    )
                    
                    # Process the streaming response
                    for chunk in response:
                        if hasattr(chunk, 'text') and chunk.text:
                            content = chunk.text
                            if callback:
                                callback(content)
                            yield content
                        elif hasattr(chunk, 'parts') and len(chunk.parts) > 0:
                            # Alternative response format
                            for part in chunk.parts:
                                if hasattr(part, 'text') and part.text:
                                    content = part.text
                                    if callback:
                                        callback(content)
                                    yield content
                
                except AttributeError as e:
                    # The API might have changed, try alternative method
                    log_message(f"Attribute error with Gemini streaming: {str(e)}. Trying alternative method...", True)
                    try:
                        # Alternative API approach
                        response = model.start_chat().send_message(prompt, stream=True)
                        for chunk in response:
                            if hasattr(chunk, 'text'):
                                content = chunk.text
                                if callback:
                                    callback(content)
                                yield content
                    except Exception as e2:
                        error_msg = f"Error with alternative Gemini streaming: {str(e2)}"
                        log_message(error_msg, True)
                        if callback:
                            callback(f"\n\nError: {error_msg}")
                        yield f"\n\nError: {error_msg}"
                
                except Exception as e:
                    error_msg = f"Error with Gemini streaming: {str(e)}"
                    log_message(error_msg, True)
                    if callback:
                        callback(f"\n\nError: {error_msg}")
                    yield f"\n\nError: {error_msg}"
            else:
                raise ValueError(f"Unsupported model provider: {self.model_key}")
                
        except Exception as e:
            error_msg = f"Error generating streaming response: {str(e)}"
            log_message(error_msg, True)
            if callback:
                callback(f"\n\nError: {error_msg}")
            yield f"\n\nError: {error_msg}"




class DatabasePairManagementDialog(wx.Dialog):
    def __init__(self, parent, database_pairs, current_pair_name):
        super(DatabasePairManagementDialog, self).__init__(
            parent, title="Database Pair Management", 
            size=(500, 400)
        )
        
        self.parent = parent  # Save reference to parent for DB access
        self.database_pairs = database_pairs
        self.current_pair_name = current_pair_name
        self.selected_pair = current_pair_name
        self.result = None
        
        self.setup_ui()
        self.Centre()
    
    def setup_ui(self):
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Title
        title = wx.StaticText(panel, label="Manage Database Pairs")
        font = title.GetFont()
        font.SetPointSize(14)
        font.SetWeight(wx.FONTWEIGHT_BOLD)
        title.SetFont(font)
        main_sizer.Add(title, 0, wx.ALL, 10)
        
        # Current pair info
        current_info = wx.StaticText(panel, label=f"Current: {self.current_pair_name}")
        main_sizer.Add(current_info, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # Database pairs list
        list_label = wx.StaticText(panel, label="Available Database Pairs:")
        main_sizer.Add(list_label, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        
        # Create list box with pairs
        self.pairs_list = wx.ListBox(panel, choices=list(self.database_pairs.keys()), 
                                    style=wx.LB_SINGLE | wx.LB_HSCROLL)
        if self.current_pair_name in self.database_pairs:
            self.pairs_list.SetStringSelection(self.current_pair_name)
        self.pairs_list.Bind(wx.EVT_LISTBOX, self.on_pair_selected)
        main_sizer.Add(self.pairs_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # Pair details
        details_label = wx.StaticText(panel, label="Pair Details:")
        main_sizer.Add(details_label, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        
        self.details_text = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 80))
        main_sizer.Add(self.details_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        
        # Buttons panel
        buttons_panel = wx.Panel(panel)
        buttons_sizer = wx.BoxSizer(wx.HORIZONTAL)
        
        # Create new pair button
        create_btn = wx.Button(buttons_panel, label="Create New Pair")
        create_btn.Bind(wx.EVT_BUTTON, self.on_create_pair)
        buttons_sizer.Add(create_btn, 1, wx.RIGHT, 5)
        
        # Switch to pair button
        self.switch_btn = wx.Button(buttons_panel, label="Switch to Selected")
        self.switch_btn.Bind(wx.EVT_BUTTON, self.on_switch_pair)
        self.switch_btn.Enable(False)
        buttons_sizer.Add(self.switch_btn, 1, wx.RIGHT, 5)
        
        # Delete pair button
        self.delete_btn = wx.Button(buttons_panel, label="Delete Selected")
        self.delete_btn.Bind(wx.EVT_BUTTON, self.on_delete_pair)
        self.delete_btn.Enable(False)
        buttons_sizer.Add(self.delete_btn, 1, wx.RIGHT, 5)
        
        # Close button
        close_btn = wx.Button(buttons_panel, label="Close")
        close_btn.Bind(wx.EVT_BUTTON, self.on_close)
        buttons_sizer.Add(close_btn, 1)
        
        buttons_panel.SetSizer(buttons_sizer)
        main_sizer.Add(buttons_panel, 0, wx.EXPAND | wx.ALL, 10)
        
        panel.SetSizer(main_sizer)
        
        # Update details display
        self.update_details_display()
    
    def on_pair_selected(self, event):
        selection = self.pairs_list.GetStringSelection()
        if selection:
            self.selected_pair = selection
            self.update_details_display()
            self.switch_btn.Enable(selection != self.current_pair_name)
            self.delete_btn.Enable(selection != "default")
    
    def update_details_display(self):
        if self.selected_pair in self.database_pairs:
            pair_data = self.database_pairs[self.selected_pair]
            created_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(pair_data.get("created", 0)))
            # Live document count from Neo4j
            live_doc_count = 0
            try:
                if hasattr(self.parent, 'neo4j_manager') and self.parent.neo4j_manager:
                    db_name = f"pair_{self.selected_pair}"
                    docs = self.parent.neo4j_manager.get_document_list(db_name)
                    live_doc_count = len(docs)
            except Exception as e:
                live_doc_count = 0
            details = f"Name: {self.selected_pair}\n"
            details += f"Description: {pair_data.get('description', 'No description')}\n"
            details += f"Created: {created_time}\n"
            details += f"Documents: {live_doc_count}\n"
            details += f"Status: {'Current' if self.selected_pair == self.current_pair_name else 'Available'}"
            self.details_text.SetValue(details)
    
    def on_create_pair(self, event):
        with wx.TextEntryDialog(self, "Enter name for new database pair:", "Create Database Pair") as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                pair_name = dlg.GetValue().strip()
                if not pair_name:
                    wx.MessageBox("Pair name cannot be empty", "Error", wx.OK | wx.ICON_ERROR)
                    return
                
                if pair_name in self.database_pairs:
                    wx.MessageBox(f"Database pair '{pair_name}' already exists", "Error", wx.OK | wx.ICON_ERROR)
                    return
                
                # Get description
                with wx.TextEntryDialog(self, "Enter description (optional):", "Pair Description") as desc_dlg:
                    description = ""
                    if desc_dlg.ShowModal() == wx.ID_OK:
                        description = desc_dlg.GetValue().strip()
                
                # Create the pair
                self.database_pairs[pair_name] = {
                    "created": time.time(),
                    "description": description or f"Database pair: {pair_name}",
                    "documents": {},
                    "document_priorities": {}
                }
                
                # Update UI
                self.pairs_list.SetItems(list(self.database_pairs.keys()))
                self.pairs_list.SetStringSelection(pair_name)
                self.selected_pair = pair_name
                self.update_details_display()
                self.switch_btn.Enable(True)
                self.delete_btn.Enable(True)
                
                wx.MessageBox(f"Created new database pair: '{pair_name}'", "Success", wx.OK | wx.ICON_INFORMATION)
    
    def on_switch_pair(self, event):
        if self.selected_pair and self.selected_pair != self.current_pair_name:
            self.result = ("switch", self.selected_pair)
            self.EndModal(wx.ID_OK)
    
    def on_delete_pair(self, event):
        if self.selected_pair and self.selected_pair != "default":
            result = wx.MessageBox(
                f"Are you sure you want to delete database pair '{self.selected_pair}'?\n\nThis will permanently remove all documents and data associated with this pair.",
                "Confirm Deletion",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION
            )
            
            if result == wx.YES:
                del self.database_pairs[self.selected_pair]
                
                # Update UI
                self.pairs_list.SetItems(list(self.database_pairs.keys()))
                if self.database_pairs:
                    self.pairs_list.SetStringSelection(list(self.database_pairs.keys())[0])
                    self.selected_pair = list(self.database_pairs.keys())[0]
                else:
                    self.selected_pair = None
                
                self.update_details_display()
                self.switch_btn.Enable(False)
                self.delete_btn.Enable(False)
                
                wx.MessageBox(f"Deleted database pair: '{self.selected_pair}'", "Success", wx.OK | wx.ICON_INFORMATION)
    
    def on_close(self, event):
        self.EndModal(wx.ID_CANCEL)
    
    def get_result(self):
        return self.result


# Import license client
try:
    from license_client import check_license
    LICENSE_AVAILABLE = True
    log_message("License client imported successfully")
except ImportError:
    LICENSE_AVAILABLE = False
    log_message("Warning: license_client.py not found. License validation will be skipped.", True)

# Main entry point
if __name__ == "__main__":
    try:
        # Set up logging
        log_file = setup_error_logging()
        
        # License validation - check before starting the app
        if LICENSE_AVAILABLE:
            log_message("Starting license validation...")
            API_URL = "https://demo.freshlook.hu/license-api/verify_license.php"
            
            # License validation with retry logic
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    if check_license(API_URL):
                        log_message("✅ License validation successful!")
                        break
                    else:
                        if attempt < max_retries - 1:
                            log_message(f"License validation failed (attempt {attempt + 1}/{max_retries}). Retrying...", True)
                        else:
                            log_message("❌ License validation failed after all attempts. Exiting application.", True)
                            sys.exit(1)
                except Exception as e:
                    if attempt < max_retries - 1:
                        log_message(f"License validation error (attempt {attempt + 1}/{max_retries}): {str(e)}. Retrying...", True)
                    else:
                        log_message(f"❌ License validation error after all attempts: {str(e)}. Exiting application.", True)
                        sys.exit(1)
        else:
            log_message("License validation skipped - license_client.py not found")
        
        # Check for Google packages first - most common issue
        log_message("Checking Google packages installation...")
        if not check_package_installed("google.generativeai"):
            log_message("Google packages not found. Installing them now...", True)
            ensure_google_packages()
        
        # Check for LLM packages and install if missing
        required_packages = {
            "openai": ["openai", "langchain_openai"],
            "anthropic": ["anthropic", "langchain_anthropic"],
            "gemini": [
                "google-api-python-client", 
                "google-api-core", 
                "google-cloud-core", 
                "google-generativeai>=0.3.0", 
                "langchain_google_genai",
                "langchain-google-genai",
                "protobuf>=4.23.0"
            ]
        }
        
        # Check config for default model
        try:
            config = load_config()
            default_model = config.get("default_model", "openai")
            log_message(f"Default model is: {default_model}")
            
            # Install packages for the default model
            if default_model in required_packages:
                missing = []
                for pkg in required_packages[default_model]:
                    # Strip version specifier for checking
                    base_pkg = pkg.split('>=')[0] if '>=' in pkg else pkg
                    base_pkg = base_pkg.replace('-', '_').split('.')[0]
                    if not check_package_installed(base_pkg):
                        missing.append(pkg)
                
                if missing:
                    log_message(f"Installing required packages for {default_model}: {', '.join(missing)}")
                    try:
                        for pkg in missing:
                            # Install each package individually for better error reporting
                            try:
                                log_message(f"Installing {pkg}...")
                                subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", pkg])
                                log_message(f"Successfully installed {pkg}")
                            except Exception as e:
                                log_message(f"Error installing {pkg}: {str(e)}", True)
                    except Exception as e:
                        log_message(f"Error during package installation: {str(e)}", True)
        except Exception as e:
            log_message(f"Error checking/installing packages: {str(e)}", True)
        
        # Initialize wx app
        app = wx.App()
        
        # Create main window
        frame = ResearchAssistantApp()
        
        # Start the main loop
        app.MainLoop()
    except Exception as e:
        error_message = f"Critical error: {str(e)}"
        print(error_message)
        log_message(error_message, True)
        log_message(traceback.format_exc(), True)
        
        # Show error in dialog
        try:
            wx.MessageBox(f"Application error: {str(e)}\nCheck error_log.txt for details.", "Error", 
                         wx.OK | wx.ICON_ERROR)
        except:
            pass