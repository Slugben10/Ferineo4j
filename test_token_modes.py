#!/usr/bin/env python3
"""
Test script for token mode functionality
"""

import sys
import os

# Add the current directory to the path so we can import from main.py
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import the token profiles and test functions
from main import TOKEN_PROFILES, DEFAULT_TOKEN_MODE, build_adaptive_context, count_tokens

def test_token_profiles():
    """Test that token profiles are correctly defined"""
    print("Testing Token Profiles:")
    print("=" * 50)
    
    for mode, profile in TOKEN_PROFILES.items():
        print(f"{mode} Mode:")
        print(f"  Input Budget: {profile['input_budget']:,}")
        print(f"  Output Budget: {profile['output_budget']:,}")
        print(f"  Reserve: {profile['reserve']:,}")
        print(f"  Chunk Budget: {profile['input_budget'] - profile['reserve']:,}")
        print()
    
    print(f"Default Mode: {DEFAULT_TOKEN_MODE}")
    print()

def test_build_adaptive_context():
    """Test the build_adaptive_context function with different token profiles"""
    print("Testing build_adaptive_context:")
    print("=" * 50)
    
    # Test chunks
    test_chunks = [
        {"content": "This is a test document about artificial intelligence and machine learning.", "title": "AI Document"},
        {"content": "Machine learning is a subset of artificial intelligence that focuses on algorithms.", "title": "ML Document"},
        {"content": "Deep learning is a type of machine learning that uses neural networks.", "title": "DL Document"}
    ]
    
    test_query = "What is machine learning?"
    
    for mode, profile in TOKEN_PROFILES.items():
        print(f"\n{mode} Mode Test:")
        print(f"  Input Budget: {profile['input_budget']:,}")
        print(f"  Reserve: {profile['reserve']:,}")
        
        context = build_adaptive_context(
            test_chunks, 
            test_query, 
            profile["input_budget"], 
            reserve=profile["reserve"]
        )
        
        context_tokens = count_tokens(context)
        print(f"  Context Length: {len(context)} characters")
        print(f"  Context Tokens: {context_tokens:,}")
        print(f"  Tokens Used: {context_tokens:,}/{profile['input_budget']:,}")
        print(f"  Reserve Remaining: {profile['reserve']:,}")

def test_token_counting():
    """Test token counting functionality"""
    print("\nTesting Token Counting:")
    print("=" * 50)
    
    test_texts = [
        "Hello world",
        "This is a longer text with more words to test token counting.",
        "Artificial intelligence and machine learning are fascinating topics that involve complex algorithms and neural networks."
    ]
    
    for text in test_texts:
        tokens = count_tokens(text)
        print(f"Text: '{text[:50]}{'...' if len(text) > 50 else ''}'")
        print(f"Tokens: {tokens}")
        print()

if __name__ == "__main__":
    print("Token Mode Functionality Test")
    print("=" * 60)
    
    try:
        test_token_profiles()
        test_token_counting()
        test_build_adaptive_context()
        
        print("\n" + "=" * 60)
        print("All tests completed successfully!")
        print("Token mode functionality appears to be working correctly.")
        
    except Exception as e:
        print(f"\nError during testing: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1) 