# RAG Upgrade Summary: main.py vs main2.py

## Overview
This document provides a detailed comparison between `main.py` (the upgraded version) and `main2.py` (the older version), documenting all changes, additions, and missing functionality that needs to be implemented in main2.py to achieve the same capabilities as main.py.

## Key Differences Summary

### 1. **Import Changes**
**main.py additions:**
- `import tiktoken  # Add tiktoken for token counting` (line 24)

**main2.py missing:**
- No tiktoken import

### 2. **Search Limit Parameters**

**main.py (upgraded limits):**
- `query_similar_text(self, query, limit=1000, use_graph=False)` (line 782)
- `similarity_search(self, query, k=1000)` (line 466)
- `get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000, model="gpt-4o-mini")` (line 5283)

**main2.py (limited search):**
- `query_similar_text(self, query, limit=5, use_graph=False)` (line 781)
- `similarity_search(self, query, k=5)` (line 465)
- Missing `get_best_chunks_with_reranking` function entirely

### 3. **Missing Functions in main2.py**

The following functions are completely missing from main2.py and need to be implemented:

#### **Token Counting Functions**
```python
def count_tokens(text, model="gpt-4o-mini"):
    """Count tokens in text using tiktoken"""
    try:
        enc = tiktoken.encoding_for_model(model)
    except:
        enc = tiktoken.get_encoding("cl100k_base")
    return len(enc.encode(text))
```

#### **Text Summarization Function**
```python
def summarize_text(text, llm, max_tokens=400):
    """Summarize text using LLM"""
    try:
        prompt = f"Summarize the following text in {max_tokens} tokens or less:\n\n{text}"
        response = llm.generate_streaming(prompt)
        return "".join(response)
    except Exception as e:
        log_message(f"Error summarizing text: {str(e)}", True)
        return text[:max_tokens]  # Fallback to truncation
```

#### **Advanced RAG Functions**
```python
def get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000, model="gpt-4o-mini"):
    """Get best chunks with reranking using LLM"""
    # Implementation with LLM-based reranking
    # This function is completely missing from main2.py
```

```python
def build_adaptive_context(chunks, query, max_tokens, model="gpt-4o-mini"):
    """Build adaptive context based on token limits"""
    # Implementation for adaptive context building
    # This function is completely missing from main2.py
```

```python
def is_longform_query(query):
    """Determine if query is longform"""
    # Implementation for query type detection
    # This function is completely missing from main2.py
```

```python
def get_all_summaries(neo4j_manager, llm):
    """Get summaries of all documents"""
    # Implementation for document summarization
    # This function is completely missing from main2.py
```

### 4. **Enhanced RAG Chain Implementation**

**main.py has enhanced RAG chain:**
```python
def create_rag_chain(neo4j_manager, llm_client):
    """Create enhanced RAG chain with token-aware retrieval"""
    # Implementation with:
    # - Token counting
    # - Adaptive context building
    # - Reranking
    # - Longform query detection
    # - Document summarization
```

**main2.py has basic RAG chain:**
```python
def create_rag_chain(neo4j_manager, llm_client):
    """Create basic RAG chain"""
    # Basic implementation without advanced features
```

### 5. **Search Algorithm Improvements**

**main.py enhancements:**
- **Enhanced relevance scoring** in graph search with `relevance_score` calculation
- **Better text search** with `match_count` scoring
- **Priority-based sorting** with `priority_value` calculation
- **Token-aware retrieval** with higher limits (1000 vs 5)

**main2.py limitations:**
- Basic relevance scoring
- Limited search results (5 vs 1000)
- No priority-based sorting
- No token-aware retrieval

### 6. **Graph Search Improvements**

**main.py enhanced graph search:**
```python
# Enhanced query with relevance scoring
result = session.run("""
MATCH (d:Document)
WHERE d.document_id <> 'placeholder'
WITH d, 
     CASE 
        WHEN toLower(d.content) CONTAINS toLower($search_query) THEN 2.0
        ELSE 1.0 
     END AS relevance_score
ORDER BY relevance_score DESC, d.priority DESC
LIMIT $max_limit
RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, relevance_score AS score
""", search_query=query, max_limit=limit)
```

**main2.py basic graph search:**
```python
# Simple query without relevance scoring
result = session.run("""
MATCH (d:Document)
WHERE d.document_id <> 'placeholder'
RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, 1 AS score
LIMIT $limit
""", limit=limit)
```

### 7. **Text Search Improvements**

**main.py enhanced text search:**
```python
# Enhanced text search with match counting
result = session.run("""
MATCH (d:Document)
WHERE d.document_id <> 'placeholder' AND toLower(d.content) CONTAINS toLower($search_query)
WITH d, 
     LENGTH(SPLIT(toLower(d.content), toLower($search_query))) - 1 AS match_count
ORDER BY match_count DESC, d.priority DESC
LIMIT $max_limit
RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, match_count AS score
""", search_query=query, max_limit=limit)
```

**main2.py basic text search:**
```python
# Basic text search without match counting
result = session.run("""
MATCH (d:Document)
WHERE d.document_id <> 'placeholder' AND toLower(d.content) CONTAINS toLower($query)
RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, 1 AS score
LIMIT $limit
""", query=query, limit=limit)
```

## Implementation Requirements for main2.py

### 1. **Add Missing Imports**
```python
import tiktoken  # Add tiktoken for token counting
```

### 2. **Update Search Limits**
Change all search limits from 5 to 1000:
- `query_similar_text(self, query, limit=1000, use_graph=False)`
- `similarity_search(self, query, k=1000)`
- `get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000, model="gpt-4o-mini")`

### 3. **Implement Missing Functions**

#### **Token Counting Function**
```python
def count_tokens(text, model="gpt-4o-mini"):
    """Count tokens in text using tiktoken"""
    try:
        enc = tiktoken.encoding_for_model(model)
    except:
        enc = tiktoken.get_encoding("cl100k_base")
    return len(enc.encode(text))
```

#### **Text Summarization Function**
```python
def summarize_text(text, llm, max_tokens=400):
    """Summarize text using LLM"""
    try:
        prompt = f"Summarize the following text in {max_tokens} tokens or less:\n\n{text}"
        response = llm.generate_streaming(prompt)
        return "".join(response)
    except Exception as e:
        log_message(f"Error summarizing text: {str(e)}", True)
        return text[:max_tokens]  # Fallback to truncation
```

#### **Reranking Function**
```python
def get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000, model="gpt-4o-mini"):
    """Get best chunks with reranking using LLM"""
    # Get initial chunks
    vector_docs = neo4j_manager.query_similar_text(query, limit=max_chunks, use_graph=False)
    graph_docs = neo4j_manager.query_similar_text(query, limit=max_chunks, use_graph=True)
    
    # Combine and deduplicate
    all_docs = vector_docs + graph_docs
    unique_docs = {}
    for doc in all_docs:
        doc_id = doc.metadata.get("document_id")
        if doc_id not in unique_docs:
            unique_docs[doc_id] = doc
    
    # Convert to list
    docs = list(unique_docs.values())
    
    if not docs:
        return []
    
    # Rerank using LLM
    try:
        # Create reranking prompt
        rerank_prompt = f"""Given the query: "{query}"

Rate the relevance of each document chunk from 0-10 (10 being most relevant):

"""
        for i, doc in enumerate(docs[:10]):  # Limit to top 10 for reranking
            rerank_prompt += f"\nDocument {i+1}:\n{doc.page_content[:500]}...\nRelevance (0-10): "
        
        # Get LLM reranking
        llm = LLMClient(os.environ.get("OPENAI_API_KEY"), "gpt-4o-mini")
        rerank_response = llm.generate_streaming(rerank_prompt)
        rerank_text = "".join(rerank_response)
        
        # Parse scores (simplified)
        scores = []
        for i, doc in enumerate(docs[:10]):
            # Extract score from response (simplified parsing)
            score = 5.0  # Default score
            try:
                # Parse score from response
                lines = rerank_text.split('\n')
                for line in lines:
                    if f"Document {i+1}" in line and "Relevance" in line:
                        score_match = re.search(r'(\d+(?:\.\d+)?)', line)
                        if score_match:
                            score = float(score_match.group(1))
                        break
            except:
                pass
            scores.append(score)
        
        # Sort by reranked scores
        scored_docs = list(zip(docs[:10], scores))
        scored_docs.sort(key=lambda x: x[1], reverse=True)
        
        # Return reranked documents
        return [doc for doc, score in scored_docs]
        
    except Exception as e:
        log_message(f"Error in reranking: {str(e)}", True)
        return docs[:max_chunks]
```

#### **Adaptive Context Building**
```python
def build_adaptive_context(chunks, query, max_tokens, model="gpt-4o-mini"):
    """Build adaptive context based on token limits"""
    if not chunks:
        return ""
    
    # Start with query
    context = f"Query: {query}\n\nRelevant information:\n"
    query_tokens = count_tokens(context, model)
    
    # Add chunks until we approach the limit
    remaining_tokens = max_tokens - query_tokens - 500  # Reserve 500 tokens for response
    
    selected_chunks = []
    total_tokens = query_tokens
    
    for chunk in chunks:
        chunk_tokens = count_tokens(chunk.page_content, model)
        if total_tokens + chunk_tokens <= remaining_tokens:
            selected_chunks.append(chunk)
            total_tokens += chunk_tokens
        else:
            break
    
    # Build context
    for i, chunk in enumerate(selected_chunks):
        context += f"\nDocument {i+1}:\n{chunk.page_content}\n"
    
    return context
```

#### **Longform Query Detection**
```python
def is_longform_query(query):
    """Determine if query is longform"""
    # Simple heuristic: long queries are likely longform
    return len(query.split()) > 20 or len(query) > 200
```

#### **Document Summarization**
```python
def get_all_summaries(neo4j_manager, llm):
    """Get summaries of all documents"""
    try:
        documents = neo4j_manager.get_document_list()
        summaries = {}
        
        for doc_id, title, chunks, priority in documents:
            # Get document content
            with neo4j_manager.driver.session() as session:
                result = session.run("""
                MATCH (d:Document {document_id: $doc_id})
                RETURN d.content AS content
                """, doc_id=doc_id)
                
                record = result.single()
                if record:
                    content = record["content"]
                    # Generate summary
                    summary = summarize_text(content, llm, max_tokens=200)
                    summaries[title] = summary
        
        return summaries
    except Exception as e:
        log_message(f"Error getting summaries: {str(e)}", True)
        return {}
```

### 4. **Update RAG Chain Implementation**

Replace the basic RAG chain in main2.py with the enhanced version from main.py:

```python
def create_rag_chain(neo4j_manager, llm_client):
    """Create enhanced RAG chain with token-aware retrieval"""
    
    def combined_rag_chain(query):
        # Check connection
        if not neo4j_manager.connected:
            return "Database not connected. Please initialize the database first."
        
        try:
            # Determine if this is a longform query
            is_longform = is_longform_query(query)
            
            if is_longform:
                # For longform queries, get summaries
                summaries = get_all_summaries(neo4j_manager, llm_client)
                context = "Document summaries:\n"
                for title, summary in summaries.items():
                    context += f"\n{title}:\n{summary}\n"
            else:
                # For regular queries, use reranking
                chunks = get_best_chunks_with_reranking(neo4j_manager, query, max_chunks=1000)
                context = build_adaptive_context(chunks, query, max_tokens=4000)
            
            # Create prompt
            prompt = f"""You are a helpful research assistant. Use the following information to answer the user's question.

{context}

Question: {query}

Answer:"""
            
            # Generate response
            response = llm_client.generate_streaming(prompt)
            return "".join(response)
            
        except Exception as e:
            error_msg = f"Error in RAG chain: {str(e)}"
            log_message(error_msg, True)
            return f"Error: {error_msg}"
    
    return combined_rag_chain
```

### 5. **Update Search Methods**

#### **Update query_similar_text method:**
```python
def query_similar_text(self, query, limit=1000, use_graph=False):
    """Query for similar text chunks using vector store or graph relationships"""
    # Update the entire method with enhanced search algorithms from main.py
    # Include relevance scoring, match counting, and priority sorting
```

#### **Update similarity_search method:**
```python
def similarity_search(self, query, k=1000):
    """Search for similar documents with increased limit for token-aware retrieval"""
    # Update with higher limit and enhanced scoring
```

### 6. **Update Graph Search Queries**

Replace the basic graph search query with the enhanced version:

```python
# Enhanced query with relevance scoring
result = session.run("""
MATCH (d:Document)
WHERE d.document_id <> 'placeholder'
WITH d, 
     CASE 
        WHEN toLower(d.content) CONTAINS toLower($search_query) THEN 2.0
        ELSE 1.0 
     END AS relevance_score
ORDER BY relevance_score DESC, d.priority DESC
LIMIT $max_limit
RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, relevance_score AS score
""", search_query=query, max_limit=limit)
```

### 7. **Update Text Search Queries**

Replace the basic text search query with the enhanced version:

```python
# Enhanced text search with match counting
result = session.run("""
MATCH (d:Document)
WHERE d.document_id <> 'placeholder' AND toLower(d.content) CONTAINS toLower($search_query)
WITH d, 
     LENGTH(SPLIT(toLower(d.content), toLower($search_query))) - 1 AS match_count
ORDER BY match_count DESC, d.priority DESC
LIMIT $max_limit
RETURN d.content AS content, d.title AS title, d.document_id AS document_id, d.priority AS priority, match_count AS score
""", search_query=query, max_limit=limit)
```

## Summary of Required Changes

### **Critical Missing Components in main2.py:**

1. **tiktoken import** - Required for accurate token counting
2. **count_tokens function** - Essential for token-aware retrieval
3. **summarize_text function** - Required for document summarization
4. **get_best_chunks_with_reranking function** - Core RAG enhancement
5. **build_adaptive_context function** - Required for adaptive context building
6. **is_longform_query function** - Required for query type detection
7. **get_all_summaries function** - Required for document summarization
8. **Enhanced search limits** - Change from 5 to 1000
9. **Enhanced search algorithms** - Add relevance scoring and match counting
10. **Enhanced RAG chain** - Replace basic implementation with token-aware version

### **Performance Improvements in main.py:**

- **Token-aware retrieval** with accurate token counting
- **Adaptive context building** based on token limits
- **LLM-based reranking** for better relevance
- **Enhanced search algorithms** with relevance scoring
- **Document summarization** for longform queries
- **Higher search limits** (1000 vs 5) for comprehensive retrieval
- **Priority-based sorting** for better result ordering

### **Functionality Gaps in main2.py:**

- No token counting capabilities
- No adaptive context building
- No LLM-based reranking
- Limited search results (5 vs 1000)
- Basic search algorithms without relevance scoring
- No document summarization
- No longform query detection
- No priority-based result sorting

## Implementation Priority

1. **High Priority:**
   - Add tiktoken import
   - Implement count_tokens function
   - Update search limits from 5 to 1000
   - Implement get_best_chunks_with_reranking function

2. **Medium Priority:**
   - Implement build_adaptive_context function
   - Implement is_longform_query function
   - Update RAG chain implementation

3. **Low Priority:**
   - Implement summarize_text function
   - Implement get_all_summaries function
   - Enhance search algorithms with relevance scoring

This upgrade will transform main2.py from a basic RAG implementation to a sophisticated, token-aware retrieval system with advanced features for better search relevance and context management. 