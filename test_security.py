import sys
import os
import json
import secrets
import time

# Ensure bridge is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bridge.pairing_manager import PairingManager
from bridge.remote_routes import is_local_request, extract_session_token

class MockHandler:
    def __init__(self, client_ip="127.0.0.1", headers=None):
        self.client_address = (client_ip, 12345)
        self.headers = headers or {}
        self.response_status = None
        self.response_headers = {}
        self.response_body = None

    def respond_json(self, data, status=200):
        self.response_status = status
        self.response_body = data

    def send_response(self, status):
        self.response_status = status

    def send_header(self, k, v):
        self.response_headers[k] = v

    def end_headers(self):
        pass

    @property
    def wfile(self):
        class DummyWfile:
            def write(inner_self, b):
                pass
        return DummyWfile()

def test_all():
    print("[*] Starting security test suite...")
    
    # 1. Test Cloudflare Tunnel detection & is_local_request
    local_h = MockHandler("127.0.0.1", {})
    assert is_local_request(local_h) is True, "Direct localhost should be recognized as local"

    cf_h = MockHandler("127.0.0.1", {"CF-Ray": "89abcdef12345678-SJC"})
    assert is_local_request(cf_h) is False, "Request with CF-Ray must NOT be treated as local"

    cf_ip_h = MockHandler("127.0.0.1", {"CF-Connecting-IP": "203.0.113.195"})
    assert is_local_request(cf_ip_h) is False, "Request with CF-Connecting-IP must NOT be treated as local"

    external_ip_h = MockHandler("192.168.1.50", {})
    assert is_local_request(external_ip_h) is False, "External LAN IP must NOT be treated as local"
    print("  [PASSED] Cloudflare Tunnel spoofing/detection tests.")

    # 2. Test PairingManager security & brute force lockout
    pm = PairingManager()
    # Clean test state in memory
    pm.pending_requests.clear()
    pm.devices.clear()

    res = pm.request_pairing_from_mobile("user@example.com", "TestPhone")
    assert res["success"] is True

    pending = pm.get_pc_pending_codes()
    assert len(pending) == 1
    real_code = pending[0]["pairing_code"]
    assert len(real_code) == 6 and real_code.isdigit(), "Code must be 6 digits"

    # Test that get_connected_devices_public strips session_token
    dummy_token = secrets.token_hex(32)
    pm.devices[dummy_token] = {
        "email": "user@example.com",
        "device_name": "TestPhone",
        "paired_time_str": "now",
        "last_active": time.time(),
        "role": "admin"
    }
    pm.save_devices()
    public_devs = pm.get_connected_devices_public()
    assert len(public_devs) == 1
    assert "session_token" not in public_devs[0], "session_token MUST NEVER be leaked in public device list"
    assert dummy_token not in json.dumps(public_devs), "Token must not appear anywhere in public payload"
    print("  [PASSED] session_token leakage prevention test.")

    # Test brute force lockout after 5 failed attempts
    for i in range(4):
        err_res = pm.verify_and_pair_from_mobile("user@example.com", "000000", "TestPhone")
        assert err_res["success"] is False, "Wrong code should fail"
        assert "user@example.com" in pm.pending_requests, "Pending request should still exist before 5 attempts"

    # 5th attempt -> should purge code
    err_res5 = pm.verify_and_pair_from_mobile("user@example.com", "000000", "TestPhone")
    assert err_res5["success"] is False, "5th wrong code should fail"
    assert "user@example.com" not in pm.pending_requests, "Pending request must be purged after 5 failed attempts"
    print("  [PASSED] 5-attempt brute-force lockout test.")

    # Test valid pairing
    pm.request_pairing_from_mobile("user2@example.com", "Phone2")
    real_code2 = pm.get_pc_pending_codes()[0]["pairing_code"]
    pair_res = pm.verify_and_pair_from_mobile("user2@example.com", real_code2, "Phone2")
    assert pair_res["success"] is True, "Valid code should succeed"
    assert "session_token" in pair_res, "Session token must be returned upon valid pairing"
    token = pair_res["session_token"]
    assert pm.validate_session(token) is not None, "Token must be validated"
    assert pm.validate_session("fake_token_xyz") is None, "Fake token must be rejected"
    print("  [PASSED] Secure pairing and session token validation test.")

    # 3. Test token extraction
    h_header = MockHandler(headers={"X-Session-Token": "tok_header_123"})
    assert extract_session_token(h_header) == "tok_header_123"

    h_bearer = MockHandler(headers={"Authorization": "Bearer tok_bearer_456"})
    assert extract_session_token(h_bearer) == "tok_bearer_456"
    print("  [PASSED] X-Session-Token and Bearer token extraction test.")

    # 4. Test CORS origin isolation
    from start_bridge import BridgeRequestHandler
    cors_h = BridgeRequestHandler.__new__(BridgeRequestHandler)
    cors_h.headers = {"Origin": "https://malicious-site.com"}
    sent_headers = {}
    cors_h.send_header = lambda k, v: sent_headers.update({k: v})
    cors_h._apply_cors_headers()
    assert "Access-Control-Allow-Origin" not in sent_headers, "Malicious origin must be rejected without CORS headers"

    cors_h.headers = {"Origin": "https://random-uuid.trycloudflare.com"}
    cors_h._apply_cors_headers()
    assert sent_headers.get("Access-Control-Allow-Origin") == "https://random-uuid.trycloudflare.com", "Cloudflare tunnel origin should be allowed"
    print("  [PASSED] CORS restriction and origin whitelist test.")

    print("\nALL SECURITY CHECKS PASSED PERFECTLY!")

if __name__ == "__main__":
    test_all()
