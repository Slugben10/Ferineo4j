import requests
import json

def test_license_server():
    """Test if the license server is working"""
    api_url = "https://demo.freshlook.hu/license-api/verify_license.php"
    
    # Test data
    test_payload = {
        "license_key": "TEST123",
        "machine_id": "123456789"
    }
    
    try:
        print(f"Testing license server at: {api_url}")
        resp = requests.post(api_url, json=test_payload, timeout=10)
        print(f"Response status: {resp.status_code}")
        print(f"Response headers: {dict(resp.headers)}")
        
        if resp.status_code == 200:
            try:
                data = resp.json()
                print(f"Response JSON: {json.dumps(data, indent=2)}")
                return True
            except json.JSONDecodeError:
                print(f"Response text (not JSON): {resp.text}")
                return False
        else:
            print(f"Error response: {resp.text}")
            return False
            
    except requests.exceptions.RequestException as e:
        print(f"Connection error: {e}")
        return False

if __name__ == "__main__":
    print("Testing license server...")
    if test_license_server():
        print("✅ Server is responding correctly")
    else:
        print("❌ Server test failed") 