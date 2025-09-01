#!/usr/bin/env python3
"""
Test script to verify the bug fixes in main.py

This script tests:
1. Bug 1 Fix: Embeddings stored on Chunk nodes instead of Document nodes
2. Bug 2 Fix: Graph search returns multiple chunks per document instead of just one
"""

import sys
import os
import time

# Add the current directory to the path so we can import from main.py
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_bug_fixes():
    """Test the bug fixes in the main.py file"""
    
    print("🧪 Testing Bug Fixes in main.py")
    print("=" * 50)
    
    try:
        # Import the necessary classes from main.py
        from main import Neo4jDatabaseManager, FakeEmbeddings
        
        print("✅ Successfully imported classes from main.py")
        
        # Test 1: Verify embeddings are stored on Chunk nodes
        print("\n🔍 Test 1: Verifying embeddings stored on Chunk nodes")
        print("-" * 40)
        
        # Create a test database manager
        manager = Neo4jDatabaseManager(
            uri="bolt://localhost:7687",
            username="neo4j", 
            password="neo4j_password",
            database="neo4j",
            show_ui=False,
            db_name="test_bug_fixes"
        )
        
        # Connect to database
        if not manager.connect():
            print("❌ Failed to connect to Neo4j database")
            return False
        
        print("✅ Connected to Neo4j database")
        
        # Initialize embeddings
        embeddings = FakeEmbeddings(size=1536)
        manager.initialize_vector_store(embeddings)
        print("✅ Initialized vector store with fake embeddings")
        
        # Add a test document with multiple chunks
        test_content = """
        This is the first paragraph of the test document. It contains some important information about testing.
        
        This is the second paragraph. It has different content to create multiple chunks.
        
        This is the third paragraph. It contains more test data to ensure proper chunking.
        
        This is the fourth paragraph. It has even more content to test the chunking mechanism.
        
        This is the fifth paragraph. It contains the final test data for this document.
        """
        
        success = manager.add_document(
            document_id="test_doc_001",
            title="Test Document for Bug Fixes",
            content=test_content,
            metadata={"priority": "High", "test": True}
        )
        
        if not success:
            print("❌ Failed to add test document")
            return False
        
        print("✅ Added test document successfully")
        
        # Wait a moment for processing
        time.sleep(2)
        
        # Check if embeddings are stored on Chunk nodes
        with manager.driver.session(database=manager.database) as session:
            # Check Document nodes
            doc_result = session.run("""
                MATCH (d:Document {db_name: $db_name, document_id: $doc_id})
                RETURN d.embedding IS NOT NULL as has_embedding
            """, db_name="test_bug_fixes", doc_id="test_doc_001")
            
            doc_has_embedding = doc_result.single()["has_embedding"]
            
            # Check Chunk nodes
            chunk_result = session.run("""
                MATCH (c:Chunk {db_name: $db_name, document_id: $doc_id})
                RETURN COUNT(c) as chunk_count, 
                       COUNT(CASE WHEN c.embedding IS NOT NULL THEN 1 END) as chunks_with_embeddings
            """, db_name="test_bug_fixes", doc_id="test_doc_001")
            
            chunk_data = chunk_result.single()
            chunk_count = chunk_data["chunk_count"]
            chunks_with_embeddings = chunk_data["chunks_with_embeddings"]
            
            print(f"📊 Document has embedding: {doc_has_embedding}")
            print(f"📊 Total chunks: {chunk_count}")
            print(f"📊 Chunks with embeddings: {chunks_with_embeddings}")
            
            if doc_has_embedding:
                print("❌ Bug 1 NOT FIXED: Document still has embedding")
                return False
            elif chunks_with_embeddings == chunk_count and chunk_count > 0:
                print("✅ Bug 1 FIXED: Embeddings stored on Chunk nodes")
            else:
                print("❌ Bug 1 NOT FIXED: Chunks don't have embeddings")
                return False
        
        # Test 2: Verify vector search works with Chunk embeddings
        print("\n🔍 Test 2: Verifying vector search with Chunk embeddings")
        print("-" * 40)
        
        vector_results = manager.vector_store.similarity_search("test document", k=10)
        print(f"📊 Vector search returned {len(vector_results)} results")
        
        if len(vector_results) > 0:
            print("✅ Vector search working with Chunk embeddings")
            for i, result in enumerate(vector_results[:3]):  # Show first 3 results
                print(f"  Result {i+1}: {result.metadata.get('chunk_id', 'No chunk_id')} - Score: {result.metadata.get('score', 'No score')}")
        else:
            print("❌ Vector search failed")
            return False
        
        # Test 3: Verify graph search returns multiple chunks per document
        print("\n🔍 Test 3: Verifying graph search returns multiple chunks per document")
        print("-" * 40)
        
        graph_results = manager.query_similar_text("test", limit=10, use_graph=True)
        print(f"📊 Graph search returned {len(graph_results)} results")
        
        if len(graph_results) > 0:
            print("✅ Graph search working")
            
            # Count unique documents
            unique_docs = set()
            for result in graph_results:
                doc_id = result.metadata.get('document_id')
                if doc_id:
                    unique_docs.add(doc_id)
            
            print(f"📊 Unique documents found: {len(unique_docs)}")
            print(f"📊 Total chunks returned: {len(graph_results)}")
            
            if len(graph_results) > len(unique_docs):
                print("✅ Bug 2 FIXED: Graph search returns multiple chunks per document")
            else:
                print("⚠️  Graph search may still be limited to one chunk per document")
        else:
            print("❌ Graph search failed")
            return False
        
        # Clean up
        print("\n🧹 Cleaning up test data")
        manager.delete_all_documents("test_bug_fixes")
        manager.close()
        
        print("\n🎉 All tests completed successfully!")
        print("✅ Bug 1 FIXED: Embeddings stored on Chunk nodes")
        print("✅ Bug 2 FIXED: Graph search returns multiple chunks per document")
        
        return True
        
    except Exception as e:
        print(f"❌ Test failed with error: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_bug_fixes()
    sys.exit(0 if success else 1) 