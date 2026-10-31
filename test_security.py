import sys
import os
import json
import secrets
import time
import hashlib

# Ensure bridge is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bridge.pairing_manager import PairingManager, is_valid_email, hash_token, TOKEN_IDLE_EXPIRY_SECONDS
from bridge.remote_routes import (
    is_local_request,
    extract_session_token,
    is_valid_conversation_id,
    check_ip_rate_limit,
    _IP_RATE_LIMITS,
    handle_remote_post,
    handle_remote_get
)
from start_bridge import BridgeRequestHandler

class MockHandler:
    def __init__(self, client_ip="127.0.0.1", headers=None, rfile_bytes=b"{}"):
        self.client_address = (client_ip, 12345)
        self.headers = headers or {}
        self.response_status = None
        self.response_headers = {}
        self.response_body = None
        self.path = ""
        import io
        self.rfile = io.BytesIO(rfile_bytes)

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
    
    # 1. Cloudflare Tunnel detection & is_local_request
    local_h = MockHandler("127.0.0.1", {})
    assert is_local_request(local_h) is True, "Direct localhost should be recognized as local"

    cf_h = MockHandler("127.0.0.1", {"CF-Ray": "89abcdef12345678-SJC"})
    assert is_local_request(cf_h) is False, "Request with CF-Ray must NOT be treated as local"

    cf_ip_h = MockHandler("127.0.0.1", {"CF-Connecting-IP": "203.0.113.195"})
    assert is_local_request(cf_ip_h) is False, "Request with CF-Connecting-IP must NOT be treated as local"

    external_ip_h = MockHandler("192.168.1.50", {})
    assert is_local_request(external_ip_h) is False, "External LAN IP must NOT be treated as local"
    print("  [PASSED] 1. Cloudflare Tunnel spoofing/detection tests.")

    # 2. Strict Email regex validation
    assert is_valid_email("alice@example.com") is True
    assert is_valid_email("bob.builder+test@corp.sub.domain.org") is True
    assert is_valid_email("invalid_no_at") is False
    assert is_valid_email("invalid@bad") is False
    assert is_valid_email("@bad.com") is False
    assert is_valid_email("user@.com") is False
    assert is_valid_email("<script>alert(1)</script>@test.com") is False
    assert is_valid_email("user@evil;rm -rf /;.com") is False
    print("  [PASSED] 2. Strict email RFC-regex validation tests.")

    # 3. Conversation ID regex validation
    assert is_valid_conversation_id("abc123_-") is True
    assert is_valid_conversation_id("conv-uuid-1234-abcd-ef01") is True
    assert is_valid_conversation_id("../traversal") is False
    assert is_valid_conversation_id("../../etc/passwd") is False
    assert is_valid_conversation_id("spaces in id") is False
    assert is_valid_conversation_id("id_with_special$char") is False
    assert is_valid_conversation_id("a" * 129) is False  # > 128 chars
    assert is_valid_conversation_id("a" * 128) is True   # max 128 chars
    print("  [PASSED] 3. Strict conversation_id regex validation tests.")

    # 4. SHA-256 session token hashing and 30-day idle expiry
    pm = PairingManager()
    pm.pending_requests.clear()
    pm.devices.clear()

    pair_req = pm.request_pairing_from_mobile("test@domain.com", "TestPhone")
    assert pair_req["success"] is True
    pending_list = pm.get_pc_pending_codes()
    assert len(pending_list) == 1
    code = pending_list[0]["pairing_code"]

    verify_res = pm.verify_and_pair_from_mobile("test@domain.com", code, "TestPhone")
    assert verify_res["success"] is True
    raw_token = verify_res["session_token"]
    expected_hash = hash_token(raw_token)

    # In storage, raw token must NOT exist as a key; only its SHA-256 hash must exist!
    assert raw_token not in pm.devices, "Raw token MUST NOT be stored as key in memory/disk!"
    assert expected_hash in pm.devices, "SHA-256 hash of token MUST be the storage key!"

    # Session validation with raw token
    dev = pm.validate_session(raw_token)
    assert dev is not None, "Raw token must successfully validate against hashed storage"
    assert dev["email"] == "test@domain.com"

    # Idle expiry test (30 days)
    dev["last_active"] = time.time() - (TOKEN_IDLE_EXPIRY_SECONDS + 10)
    pm.save_devices()
    assert pm.validate_session(raw_token) is None, "Token inactive for >30 days must be expired and purged"
    print("  [PASSED] 4. SHA-256 session token hashing & 30-day idle expiry tests.")

    # 5. 5-attempt brute-force lockout
    pm.pending_requests.clear()
    pm.request_pairing_from_mobile("user3@domain.com", "Phone3")
    for _ in range(4):
        err = pm.verify_and_pair_from_mobile("user3@domain.com", "000000", "Phone3")
        assert err["success"] is False
        assert "user3@domain.com" in pm.pending_requests
    # 5th attempt locks & purges
    err5 = pm.verify_and_pair_from_mobile("user3@domain.com", "000000", "Phone3")
    assert err5["success"] is False
    assert "user3@domain.com" not in pm.pending_requests, "Request must be purged after 5 failed attempts"
    print("  [PASSED] 5. 5-attempt brute-force lockout tests.")

    # 6. Per-IP rate limiting (10 requests per minute)
    test_ip = "198.51.100.42"
    _IP_RATE_LIMITS[test_ip].clear()
    for i in range(10):
        assert check_ip_rate_limit(test_ip) is True, f"Request {i+1} should be allowed"
    # 11th request must be rate limited
    assert check_ip_rate_limit(test_ip) is False, "11th request in <1 min must be rejected (429)"

    # Integration test with handle_remote_post rate limiting
    rl_handler = MockHandler("127.0.0.1", {"CF-Connecting-IP": test_ip})
    handle_remote_post(rl_handler, "/api/remote/pairing/request-code", {"email": "spam@domain.com"})
    assert rl_handler.response_status == 429, "Rate limited IP must receive HTTP 429"
    print("  [PASSED] 6. Per-IP rate limiting (10 req/min) tests.")

    # 7. Reject POST bodies > 10 MB with 413
    large_handler = BridgeRequestHandler.__new__(BridgeRequestHandler)
    large_handler.headers = {"Content-Length": str(11 * 1024 * 1024)}  # 11 MB
    large_handler.path = "/api/remote/agent/command"
    resp_holder = {}
    large_handler.respond_json = lambda data, status=200: resp_holder.update({"status": status, "data": data})
    large_handler.do_POST()
    assert resp_holder.get("status") == 413, "Body > 10MB must be rejected with 413 Payload Too Large"
    print("  [PASSED] 7. POST payload > 10 MB rejected with HTTP 413 tests.")

    # 8. CORS origin isolation
    cors_h = BridgeRequestHandler.__new__(BridgeRequestHandler)
    cors_h.headers = {"Origin": "https://malicious-site.com"}
    sent_headers = {}
    cors_h.send_header = lambda k, v: sent_headers.update({k: v})
    cors_h._apply_cors_headers()
    assert "Access-Control-Allow-Origin" not in sent_headers, "Malicious origin must be rejected without CORS headers"
    print("  [PASSED] 8. CORS restriction and origin whitelist tests.")

    print("\nALL 8/8 EXTENDED SECURITY TESTS PASSED PERFECTLY!")

if __name__ == "__main__":
    test_all()
