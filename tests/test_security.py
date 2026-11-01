"""
Security regression tests for the Antigravity Mobile Remote bridge.
Run:  python tests/test_security.py
Starts the bridge on a random port (no tunnel, temp data dir) and probes it over HTTP.
"""
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = tempfile.mkdtemp(prefix="amr_test_")
os.environ["AMR_DATA_DIR"] = DATA_DIR
sys.path.insert(0, ROOT)


def free_port(min_p=41000, max_p=43000):
    for _ in range(50):
        candidate = random.randint(min_p, max_p)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", candidate))
            s.close()
            return candidate
        except OSError:
            continue
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port(41000, 43000)
BASE = f"http://127.0.0.1:{PORT}"
_ip_counter = [0]


def fresh_ip():
    _ip_counter[0] += 1
    return f"203.0.113.{_ip_counter[0]}"


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)


def pair(email, ip=None):
    tunnel = {"CF-Connecting-IP": ip or fresh_ip()}
    st, raw, _ = call("POST", "/api/remote/pairing/request-code", {"email": email, "device_name": "t"}, tunnel)
    assert st == 200 and json.loads(raw)["success"], raw
    st, raw, _ = call("GET", "/api/remote/pc/pending-requests")  # local host view
    code = [r for r in json.loads(raw)["pending_requests"] if r["email"] == email][0]["pairing_code"]
    st, raw, _ = call("POST", "/api/remote/pairing/verify", {"email": email, "code": code, "device_name": "t"}, tunnel)
    return json.loads(raw)


class BridgeSecurityTests(unittest.TestCase):
    proc = None

    @classmethod
    def setUpClass(cls):
        env = dict(os.environ, AMR_PORT=str(PORT), AMR_DATA_DIR=DATA_DIR, PYTHONIOENCODING="utf-8")
        cls.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "start_bridge.py"), "--no-tunnel"],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("bridge did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(5)

    def test_pc_endpoints_forbidden_through_tunnel(self):
        for hdr in ({"CF-Connecting-IP": "1.2.3.4"}, {"CF-Ray": "abc"}, {"X-Forwarded-For": "1.2.3.4"}):
            for path in ("/api/remote/pc/pending-requests", "/api/remote/pairing/pending",
                         "/api/remote/tunnel/info", "/host"):
                st, _, _ = call("GET", path, headers=hdr)
                self.assertEqual(st, 403, f"{path} {hdr}")
            st, _, _ = call("POST", "/api/remote/pc/revoke", {"device_id": "x"}, hdr)
            self.assertEqual(st, 403)
        st, _, _ = call("GET", "/api/remote/pc/pending-requests")
        self.assertEqual(st, 200)

    def test_pairing_end_to_end_and_token_works(self):
        res = pair("e2e@example.com")
        self.assertTrue(res["success"], res)
        tok = res["session_token"]
        st, _, _ = call("GET", "/api/remote/conversations", headers={"Authorization": "Bearer " + tok, "CF-Connecting-IP": "9.9.9.9"})
        self.assertEqual(st, 200)

    def test_read_endpoints_require_token(self):
        tok = pair("reader@example.com")["session_token"]
        cf = {"CF-Connecting-IP": "9.9.9.8"}
        for path in ("/api/remote/conversations", "/api/remote/conversation/history?id=abc-123", "/api/remote/commands/logs"):
            st, _, _ = call("GET", path, headers=cf)
            self.assertEqual(st, 401, path)
            st, _, _ = call("GET", path, headers=dict(cf, Authorization="Bearer wrong"))
            self.assertEqual(st, 401, path)
            st, _, _ = call("GET", path, headers=dict(cf, Authorization="Bearer " + tok))
            self.assertEqual(st, 200, path)
        st, _, _ = call("POST", "/api/remote/agent/command", {"conversation_id": "a", "prompt": "x"}, cf)
        self.assertEqual(st, 401)
        st, _, _ = call("GET", "/api/remote/conversation/history?id=../../etc", headers=dict(cf, Authorization="Bearer " + tok))
        self.assertEqual(st, 400)

    def test_no_endpoint_leaks_session_token(self):
        tok = pair("leak@example.com")["session_token"]
        auth = {"Authorization": "Bearer " + tok}
        for path in ("/api/remote/pc/pending-requests", "/api/remote/pairing/pending", "/api/remote/tunnel/info",
                     "/api/remote/conversations", "/api/remote/commands/logs", "/api/remote/conversation/history?id=x"):
            st, raw, _ = call("GET", path, headers=auth)
            self.assertNotIn(tok, raw, path)
            self.assertNotIn("session_token", raw, path)
            self.assertNotIn("token_hash", raw, path)
        with open(os.path.join(DATA_DIR, "remote_paired_devices.json"), encoding="utf-8") as f:
            self.assertNotIn(tok, f.read(), "raw token stored on disk")

    def test_sixth_attempt_fails_even_with_right_code(self):
        email = "brute@example.com"
        ip = fresh_ip()
        cf = {"CF-Connecting-IP": ip}
        call("POST", "/api/remote/pairing/request-code", {"email": email}, cf)
        _, raw, _ = call("GET", "/api/remote/pc/pending-requests")
        code = [r for r in json.loads(raw)["pending_requests"] if r["email"] == email][0]["pairing_code"]
        wrong = f"{(int(code) + 1) % 1000000:06d}"
        for _ in range(5):
            _, raw, _ = call("POST", "/api/remote/pairing/verify", {"email": email, "code": wrong}, cf)
            self.assertFalse(json.loads(raw)["success"])
        _, raw, _ = call("POST", "/api/remote/pairing/verify", {"email": email, "code": code}, cf)
        self.assertFalse(json.loads(raw)["success"], "right code accepted after 5 failures")

    def test_rate_limit(self):
        cf = {"CF-Connecting-IP": fresh_ip()}
        codes = [call("POST", "/api/remote/pairing/verify", {"email": "rl@example.com", "code": "000000"}, cf)[0] for _ in range(12)]
        self.assertIn(429, codes)

    def test_revoke_by_device_id(self):
        tok = pair("revoke@example.com")["session_token"]
        _, raw, _ = call("GET", "/api/remote/pc/pending-requests")
        dev = [d for d in json.loads(raw)["paired_devices"] if d["email"] == "revoke@example.com"][0]
        st, raw, _ = call("POST", "/api/remote/pc/revoke", {"device_id": dev["device_id"]})
        self.assertTrue(json.loads(raw)["success"])
        st, _, _ = call("GET", "/api/remote/conversations", headers={"Authorization": "Bearer " + tok})
        self.assertEqual(st, 401)

    def test_no_wildcard_cors_and_body_limit(self):
        _, _, h = call("GET", "/api/remote/pc/pending-requests")
        self.assertNotIn("Access-Control-Allow-Origin", h)
        req = urllib.request.Request(BASE + "/api/remote/agent/command", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "Content-Length": str(50 * 1024 * 1024)})
        try:
            urllib.request.urlopen(req, timeout=10)
            st = 200
        except urllib.error.HTTPError as e:
            st = e.code
        except Exception:
            st = 413  # server closed connection
        self.assertEqual(st, 413)


class PairingManagerUnitTests(unittest.TestCase):
    def setUp(self):
        from bridge import pairing_manager as pm
        self.pm_mod = pm
        self.pm = pm.PairingManager()

    def test_expired_code_fails(self):
        self.pm.request_pairing_from_mobile("exp@example.com", "d")
        code = self.pm.pending_requests["exp@example.com"]["pairing_code"]
        self.pm.pending_requests["exp@example.com"]["requested_at"] -= self.pm_mod.CODE_TTL_SECONDS + 1
        res = self.pm.verify_and_pair_from_mobile("exp@example.com", code, "d")
        self.assertFalse(res["success"])

    def test_expired_session_fails(self):
        self.pm.request_pairing_from_mobile("sess@example.com", "d")
        code = self.pm.pending_requests["sess@example.com"]["pairing_code"]
        tok = self.pm.verify_and_pair_from_mobile("sess@example.com", code, "d")["session_token"]
        self.assertIsNotNone(self.pm.validate_session(tok))
        self.pm.devices[self.pm_mod.hash_token(tok)]["last_active"] -= self.pm_mod.SESSION_TTL_SECONDS + 1
        self.assertIsNone(self.pm.validate_session(tok))

    def test_legacy_file_migrated_to_hash(self):
        legacy_tok = "a" * 64
        with open(self.pm_mod.DEVICES_FILE, "w", encoding="utf-8") as f:
            json.dump({legacy_tok: {"email": "old@example.com", "session_token": legacy_tok, "last_active": time.time()}}, f)
        pm2 = self.pm_mod.PairingManager()
        with open(self.pm_mod.DEVICES_FILE, encoding="utf-8") as f:
            self.assertNotIn(legacy_tok, f.read())
        self.assertIsNotNone(pm2.validate_session(legacy_tok))

    def test_code_format(self):
        self.pm.request_pairing_from_mobile("fmt@example.com", "d")
        c = self.pm.pending_requests["fmt@example.com"]["pairing_code"]
        self.assertTrue(len(c) == 6 and c.isdigit())


if __name__ == "__main__":
    unittest.main(verbosity=2)
