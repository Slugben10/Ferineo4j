import json
import os
from datetime import datetime, timedelta

# Test the caching functionality
def test_cache():
    # Create a fake cache file
    cache_data = {
        'license_key': 'FAKE123',
        'machine_id': '185188965891256',  # Your actual machine ID
        'api_url': 'https://demo.freshlook.hu/license-api/verify_license.php',
        'cached_time': datetime.now().isoformat(),
        'status': 'valid'
    }
    
    # Save cache file
    with open('license_cache.json', 'w') as f:
        json.dump(cache_data, f, indent=2)
    
    print("✅ Created test cache file")
    print("Now run: python license_client.py")
    print("It should show 'Using cached license' instead of asking for license key")

if __name__ == "__main__":
    test_cache() 