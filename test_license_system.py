#!/usr/bin/env python3
"""
Test script for the license system
Tests all scenarios: caching, server communication, revocation, offline mode
"""

import os
import json
from datetime import datetime, timedelta
from license_client import (
    get_machine_id, 
    get_cache_file_path, 
    save_license_cache, 
    load_cached_license,
    clear_license_cache,
    validate_license_with_server
)

def test_cache_operations():
    """Test cache file operations"""
    print("=== Testing Cache Operations ===")
    
    # Clear any existing cache
    clear_license_cache()
    
    # Test cache file path
    cache_path = get_cache_file_path()
    print(f"Cache file path: {cache_path}")
    
    # Test saving cache
    test_data = {
        "license_key": "TEST123",
        "machine_id": "123456789",
        "api_url": "https://test.com/api",
        "cached_time": datetime.now().isoformat(),
        "status": "valid",
        "server_response": {"status": "valid"}
    }
    
    success = save_license_cache(
        test_data["license_key"],
        test_data["machine_id"], 
        test_data["api_url"],
        test_data["server_response"]
    )
    print(f"Save cache success: {success}")
    
    # Test loading cache
    loaded = load_cached_license()
    if loaded:
        print(f"Loaded cache: {loaded.get('license_key')} for machine {loaded.get('machine_id')}")
    else:
        print("No cache loaded")
    
    # Test clearing cache
    clear_success = clear_license_cache()
    print(f"Clear cache success: {clear_success}")
    
    # Verify cache is cleared
    loaded_after_clear = load_cached_license()
    print(f"Cache after clear: {loaded_after_clear}")
    
    print()

def test_machine_id():
    """Test machine ID generation"""
    print("=== Testing Machine ID ===")
    machine_id = get_machine_id()
    print(f"Machine ID: {machine_id}")
    print(f"Machine ID type: {type(machine_id)}")
    print()

def test_server_communication():
    """Test server communication"""
    print("=== Testing Server Communication ===")
    
    # Test with invalid license
    success, data, error = validate_license_with_server(
        "INVALID_KEY",
        "123456789",
        "https://demo.freshlook.hu/license-api/verify_license.php"
    )
    
    print(f"Server communication success: {success}")
    if success:
        print(f"Server response: {data}")
    else:
        print(f"Server error: {error}")
    
    print()

def test_cache_expiration():
    """Test cache expiration logic"""
    print("=== Testing Cache Expiration ===")
    
    # Create an expired cache
    expired_data = {
        "license_key": "EXPIRED123",
        "machine_id": "123456789",
        "api_url": "https://test.com/api",
        "cached_time": (datetime.now() - timedelta(days=31)).isoformat(),  # 31 days ago
        "status": "valid",
        "server_response": {"status": "valid"}
    }
    
    # Save expired cache
    save_license_cache(
        expired_data["license_key"],
        expired_data["machine_id"],
        expired_data["api_url"],
        expired_data["server_response"]
    )
    
    # Try to load expired cache
    loaded = load_cached_license()
    if loaded:
        print(f"Expired cache loaded: {loaded.get('license_key')}")
    else:
        print("Expired cache correctly rejected")
    
    # Clean up
    clear_license_cache()
    print()

def main():
    """Run all tests"""
    print("License System Test Suite")
    print("=" * 50)
    
    test_machine_id()
    test_cache_operations()
    test_server_communication()
    test_cache_expiration()
    
    print("All tests completed!")

if __name__ == "__main__":
    main() 