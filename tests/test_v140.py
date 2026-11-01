import os
import sys
import unittest
import random
import socket
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
import json
import hashlib
from unittest.mock import patch, MagicMock
from io import BytesIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bridge.app_platform import (
    get_app_dir,
    get_data_dir,
    verify_cloudflared_checksum,
    ensure_cloudflared,
    get_startup_status,
    set_startup_status,
)


def free_port(min_p=46000, max_p=48000):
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


PORT = free_port(46000, 48000)
BASE = f"http://127.0.0.1:{PORT}"


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)


class TestAppPlatformUnit(unittest.TestCase):
    """Unit tests for platform helpers: checksum verification, data dir resolution, startup toggle."""

    def test_verify_cloudflared_checksum_empty_returns_false(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bin_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
            sample_file = os.path.join(tmpdir, bin_name)
            with open(sample_file, "wb") as f:
                f.write(b"content")

            # Must return False (not True) when expected_sha256 is empty or whitespace
            self.assertFalse(verify_cloudflared_checksum(sample_file, ""))
            self.assertFalse(verify_cloudflared_checksum(sample_file, "   "))
            self.assertFalse(verify_cloudflared_checksum(sample_file, None))
            self.assertFalse(verify_cloudflared_checksum("non_existent_file.bin", "abc"))

    def test_cloudflared_checksum_rejects_tampered_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bin_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
            tampered_bin = os.path.join(tmpdir, bin_name)
            with open(tampered_bin, "wb") as f:
                f.write(b"tampered binary malicious content")

            expected_sha = "0000000000000000000000000000000000000000000000000000000000000000"
            self.assertFalse(verify_cloudflared_checksum(tampered_bin, expected_sha))

            # ensure_cloudflared on an existing file that fails checksum must raise ValueError
            with self.assertRaises(ValueError):
                ensure_cloudflared(dest_dir=tmpdir, expected_sha256=expected_sha, download_url="http://127.0.0.1:9/dummy")

    def test_cloudflared_checksum_accepts_valid_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bin_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
            valid_bin = os.path.join(tmpdir, bin_name)
            payload = b"authentic cloudflared binary payload 2026"
            actual_sha = hashlib.sha256(payload).hexdigest()
            with open(valid_bin, "wb") as f:
                f.write(payload)

            self.assertTrue(verify_cloudflared_checksum(valid_bin, actual_sha))
            # ensure_cloudflared should return existing valid file without downloading
            res = ensure_cloudflared(dest_dir=tmpdir, expected_sha256=actual_sha)
            self.assertEqual(res, valid_bin)

    def test_ensure_cloudflared_refuses_when_no_hash_known(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # When expected_sha256 is explicitly passed as empty string
            with self.assertRaises(ValueError):
                ensure_cloudflared(dest_dir=tmpdir, expected_sha256="")

    def test_ensure_cloudflared_mocked_download_never_hits_network(self):
        payload = b"mocked official cloudflared binary content"
        actual_sha = hashlib.sha256(payload).hexdigest()

        mock_resp = MagicMock()
        mock_resp.read = MagicMock(side_effect=[payload, b""])
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
            with tempfile.TemporaryDirectory() as tmpdir:
                res = ensure_cloudflared(dest_dir=tmpdir, expected_sha256=actual_sha, download_url="https://mocked.example.com/cf")
                self.assertTrue(os.path.exists(res))
                with open(res, "rb") as f:
                    self.assertEqual(f.read(), payload)
                mock_urlopen.assert_called_once()

    def test_data_dir_resolves_under_localappdata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            old_amr_data = os.environ.pop("AMR_DATA_DIR", None)
            old_amr_app = os.environ.pop("AMR_APP_DIR", None)
            old_localappdata = os.environ.get("LOCALAPPDATA")
            try:
                os.environ["LOCALAPPDATA"] = tmpdir
                app_dir = get_app_dir()
                data_dir = get_data_dir()
                expected_app_dir = os.path.join(tmpdir, "AntigravityRemote")
                expected_data_dir = os.path.join(expected_app_dir, "data")
                self.assertEqual(os.path.normpath(app_dir), os.path.normpath(expected_app_dir))
                self.assertEqual(os.path.normpath(data_dir), os.path.normpath(expected_data_dir))
                self.assertTrue(os.path.isdir(data_dir))
            finally:
                if old_localappdata is not None:
                    os.environ["LOCALAPPDATA"] = old_localappdata
                else:
                    os.environ.pop("LOCALAPPDATA", None)
                if old_amr_data is not None:
                    os.environ["AMR_DATA_DIR"] = old_amr_data
                if old_amr_app is not None:
                    os.environ["AMR_APP_DIR"] = old_amr_app

    def test_startup_target_path_with_single_quote_handled_safely(self):
        if os.name == "nt":
            # Test path containing a single quote (e.g. user directory with apostrophe)
            quoted_path = r"C:\Program Files\John's Tools\AntigravityRemote.exe"
            ok = set_startup_status(True, target_path=quoted_path)
            self.assertTrue(ok)
            status = get_startup_status()
            self.assertTrue(status.get("enabled"))
            self.assertIn("John's Tools", status.get("command", ""))
            # Clean up
            ok_off = set_startup_status(False)
            self.assertTrue(ok_off)
            status_after = get_startup_status()
            self.assertFalse(status_after.get("enabled"))
        else:
            # On non-Windows, startup toggle should cleanly return False without crashing
            ok = set_startup_status(True, target_path="/tmp/user's_app/bin")
            self.assertFalse(ok)
            status = get_startup_status()
            self.assertFalse(status.get("supported"))


class TestV140HttpStartup(unittest.TestCase):
    """Integration HTTP tests for v1.4.0 endpoints: startup toggle local-only enforcement."""
    proc = None
    data_dir = None

    @classmethod
    def setUpClass(cls):
        cls.data_dir = tempfile.mkdtemp(prefix="amr_v140_test_")
        env = dict(os.environ, AMR_PORT=str(PORT), AMR_DATA_DIR=cls.data_dir, PYTHONIOENCODING="utf-8")
        cls.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "start_bridge.py"), "--no-tunnel"],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("bridge failed to start for v1.4.0 test")

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(5)

    def test_startup_toggle_local_only_get(self):
        # 1. Non-local request (simulated via X-Forwarded-For or external client)
        st, raw, _ = call("GET", "/api/host/startup", headers={"X-Forwarded-For": "203.0.113.50"})
        self.assertEqual(st, 403)
        self.assertIn("Forbidden", raw)

        # 2. Local request succeeds
        st, raw, _ = call("GET", "/api/host/startup")
        self.assertEqual(st, 200)
        data = json.loads(raw)
        self.assertTrue(data.get("success"))
        self.assertIn("supported", data)

    def test_startup_toggle_local_only_post(self):
        # 1. Non-local request rejected
        st, raw, _ = call("POST", "/api/host/startup", body={"enabled": True}, headers={"X-Forwarded-For": "198.51.100.22"})
        self.assertEqual(st, 403)
        self.assertIn("Forbidden", raw)

        # 2. Local request succeeds and is platform-aware
        st, raw, _ = call("POST", "/api/host/startup", body={"enabled": False})
        self.assertEqual(st, 200)
        data = json.loads(raw)
        if os.name == "nt":
            self.assertTrue(data.get("success"))
            self.assertFalse(data.get("enabled"))
        else:
            self.assertFalse(data.get("supported"))


if __name__ == "__main__":
    unittest.main()
