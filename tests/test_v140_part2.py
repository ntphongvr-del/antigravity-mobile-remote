import os
import sys
import unittest
import time
import json
import re
import random
import socket
import subprocess
import tempfile
import urllib.request
import urllib.error
import hashlib
from unittest.mock import patch, MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bridge.watchdog import RoboDogWatchdog
from bridge.app_platform import (
    ensure_cloudflared,
    KNOWN_CLOUDFLARED_ARCHIVE_SHA256,
    KNOWN_CLOUDFLARED_SHA256,
)


def free_port(min_p=48500, max_p=50500):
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


PORT = free_port(48500, 50500)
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


class TestRoboDogWatchdogUnit(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="amr_wd_test_")
        self.wd = RoboDogWatchdog(data_dir=self.tmpdir)

    def tearDown(self):
        try:
            import shutil
            shutil.rmtree(self.tmpdir, ignore_errors=True)
        except Exception:
            pass

    def test_detect_cancelled(self):
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "Working on task", "created_at": "2026-11-01T10:00:00Z"},
            {"step_index": 2, "type": "GENERIC", "content": "User cancelled agent execution", "created_at": "2026-11-01T10:01:00Z"}
        ]
        alerts = self.wd.check_transcript_and_state("convo_test_1", "done", entries)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "cancelled")

    def test_detect_stalled(self):
        past_time = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 360))
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "Processing data", "created_at": past_time}
        ]
        alerts = self.wd.check_transcript_and_state("convo_test_2", "running", entries)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "stalled")
        self.assertTrue("6" in alerts[0]["reason"] or "5" in alerts[0]["reason"])

    def test_detect_loop(self):
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 30))
        tool_call = [{"function": {"name": "run_command", "arguments": '{"cmd": "git status"}'}}]
        entries = []
        for i in range(1, 6):
            entries.append({
                "step_index": i,
                "type": "PLANNER_RESPONSE",
                "tool_calls": tool_call if i in (2, 3, 4) else [],
                "created_at": now_iso
            })
        alerts = self.wd.check_transcript_and_state("convo_test_3", "running", entries)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "loop")
        self.assertIn("3 lần trong 10 bước gần đây", alerts[0]["reason"])

    def test_detect_waiting(self):
        past_time = time.time() - 180
        entries = [{"step_index": 1, "type": "GENERIC", "content": "Need approval"}]
        pending_items = {
            "p1": {"conversation_id": "convo_test_4", "created_at": past_time, "command": "rm -rf"}
        }
        alerts = self.wd.check_transcript_and_state("convo_test_4", "waiting_approval", entries, pending_items)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "waiting")
        self.assertTrue("3" in alerts[0]["reason"] or "2" in alerts[0]["reason"])

    def test_debounce_suppresses_rapid_duplicate_alerts(self):
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "User cancelled agent execution"}
        ]
        a1 = self.wd.check_transcript_and_state("convo_debounce", "done", entries)
        self.assertEqual(len(a1), 1)

        a2 = self.wd.check_transcript_and_state("convo_debounce", "done", entries)
        self.assertEqual(len(a2), 0)

    def test_snooze_suppresses_alerts(self):
        past_time = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 400))
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "Running task", "created_at": past_time}
        ]
        self.wd.snooze(minutes=30)
        alerts = self.wd.check_transcript_and_state("convo_snooze", "running", entries)
        self.assertEqual(len(alerts), 0)

    def test_toggles_suppress_alerts(self):
        self.wd.update_settings({"enabled": False})
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "User cancelled agent execution"}
        ]
        a_off = self.wd.check_transcript_and_state("convo_toggle_1", "done", entries)
        self.assertEqual(len(a_off), 0)

        self.wd.update_settings({"enabled": True, "alert_types": {"cancelled": False}})
        a_type_off = self.wd.check_transcript_and_state("convo_toggle_2", "done", entries)
        self.assertEqual(len(a_type_off), 0)

        self.wd.update_settings({"enabled": True, "alert_types": {"cancelled": True}})
        a_type_on = self.wd.check_transcript_and_state("convo_toggle_3", "done", entries)
        self.assertEqual(len(a_type_on), 1)

    def test_server_settings_persisted_to_data_dir(self):
        self.wd.update_settings({"bark_enabled": True, "popup_enabled": True})
        settings_file = os.path.join(self.tmpdir, "watchdog_settings.json")
        self.assertTrue(os.path.exists(settings_file))
        with open(settings_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertTrue(data.get("bark_enabled"))
        self.assertTrue(data.get("popup_enabled"))

        wd2 = RoboDogWatchdog(data_dir=self.tmpdir)
        self.assertTrue(wd2.settings["bark_enabled"])
        self.assertTrue(wd2.settings["popup_enabled"])


class TestDarwinArchiveChecksumVerification(unittest.TestCase):
    def test_darwin_archive_and_binary_checksum(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            import tarfile
            bin_content = b"darwin cloudflared authentic binary payload"
            bin_sha = hashlib.sha256(bin_content).hexdigest()

            tgz_path = os.path.join(tmpdir, "archive.tgz")
            bin_path = os.path.join(tmpdir, "cloudflared")
            with open(bin_path, "wb") as f:
                f.write(bin_content)

            with tarfile.open(tgz_path, "w:gz") as tar:
                tar.add(bin_path, arcname="cloudflared")
            os.remove(bin_path)

            with open(tgz_path, "rb") as f:
                archive_bytes = f.read()
            archive_sha = hashlib.sha256(archive_bytes).hexdigest()

            mock_resp = MagicMock()
            mock_resp.read = MagicMock(side_effect=[archive_bytes, b""])
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.__exit__.return_value = False

            with patch("urllib.request.urlopen", return_value=mock_resp):
                with patch.dict(KNOWN_CLOUDFLARED_ARCHIVE_SHA256, {"darwin-amd64": archive_sha}):
                    with patch("bridge.app_platform.get_platform_key", return_value="darwin-amd64"):
                        res = ensure_cloudflared(
                            dest_dir=tmpdir,
                            expected_sha256=bin_sha,
                            download_url="https://mocked.example.com/cf.tgz"
                        )
                        self.assertTrue(os.path.exists(res))
                        self.assertTrue(res.endswith("cloudflared"))
                        with open(res, "rb") as f:
                            self.assertEqual(f.read(), bin_content)


class TestWebMobilePart2Requirements(unittest.TestCase):
    """Verify HTML and JavaScript safety constraints, encoding integrity, and variable bindings."""

    def setUp(self):
        with open(os.path.join(ROOT, "web", "mobile_app.html"), "r", encoding="utf-8") as f:
            self.html = f.read()
        with open(os.path.join(ROOT, "bridge", "watchdog.py"), "r", encoding="utf-8") as f:
            self.wd_py = f.read()

    def test_no_broken_question_mark_encoding_patterns(self):
        pat = re.compile(r'[a-zA-Z\u00C0-\u1EF9]\?[a-zA-Z\u00C0-\u1EF9]')
        m_wd = pat.findall(self.wd_py)
        self.assertEqual(len(m_wd), 0, f"watchdog.py contains corrupted encoding: {m_wd}")

        m_html = pat.findall(self.html)
        self.assertEqual(len(m_html), 0, f"mobile_app.html contains corrupted encoding: {m_html}")

    def test_voice_input_uses_keyboard_mic_and_clean_input_bar(self):
        # Native keyboard voice input (Samsung Keyboard / Gboard) handles voice-to-text directly.
        # In-app mic button and redundant SpeechRecognizer JS are completely removed.
        self.assertNotIn("btnMic", self.html, "In-app mic button removed in favor of keyboard mic")
        self.assertNotIn("startVoiceInput", self.html, "In-app voice JS removed")
        self.assertIn('id="promptInput"', self.html, "Prompt input must exist for keyboard dictation")
        self.assertIn('class="btn-send"', self.html, "Send button must exist")

    def test_watchdog_continue_only_prefills(self):
        self.assertIn("function handleRoboDogContinue()", self.html)
        idx = self.html.find("function handleRoboDogContinue()")
        self.assertNotEqual(idx, -1)
        func_slice = self.html[idx:idx+350]
        self.assertIn('input.value = "continue"', func_slice)
        self.assertNotIn("sendPrompt()", func_slice, "Continue button must never auto-send!")

    def test_handle_robo_dog_stop_uses_current_convo_id_and_verifies_res(self):
        self.assertIn("function handleRoboDogStop()", self.html)
        idx = self.html.find("function handleRoboDogStop()")
        func_slice = self.html[idx:idx+550]
        self.assertIn("currentConvoId", func_slice)
        self.assertNotIn("currentConversationId", func_slice)
        self.assertIn("res.ok", func_slice)

    def test_watchdog_has_no_autonomous_approval_or_execution(self):
        self.assertNotIn("approve(", self.wd_py)
        self.assertNotIn("execute(", self.wd_py)
        self.assertNotIn("run_command", self.wd_py)
        self.assertNotIn("send_message", self.wd_py)

    def test_build_apk_no_sign_compiles_java_cleanly(self):
        sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
        java = os.environ.get("JAVA_HOME")
        if not sdk or not java or not os.path.exists(sdk) or not os.path.exists(java):
            self.skipTest("ANDROID_HOME or JAVA_HOME not set in environment")

        script = os.path.join(ROOT, "android", "build_apk.py")
        res = subprocess.run([sys.executable, script, "--no-sign"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"build_apk.py --no-sign failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("Java sources and APK resources compiled", res.stdout)


class TestV140Part2HttpSnooze(unittest.TestCase):
    """Integration HTTP test: POST {minutes:30} gives snooze_until about now+1800s."""
    proc = None
    data_dir = None
    token = None

    @classmethod
    def setUpClass(cls):
        cls.data_dir = tempfile.mkdtemp(prefix="amr_v140_snooze_")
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
            raise RuntimeError("bridge failed to start for snooze test")

        tunnel = {"CF-Connecting-IP": "198.51.100.55"}
        st, raw, _ = call("POST", "/api/remote/pairing/request-code", {"email": "snooze@example.com", "device_name": "t"}, tunnel)
        st, raw, _ = call("GET", "/api/remote/pc/pending-requests")
        pending = json.loads(raw).get("pending_requests", [])
        code = [r for r in pending if r["email"] == "snooze@example.com"][0]["pairing_code"]
        st, raw, _ = call("POST", "/api/remote/pairing/verify", {"email": "snooze@example.com", "code": code, "device_name": "t"}, tunnel)
        cls.token = json.loads(raw)["session_token"]

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(5)
        try:
            import shutil
            shutil.rmtree(cls.data_dir, ignore_errors=True)
        except Exception:
            pass

    def test_snooze_post_minutes_30_gives_now_plus_1800s(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        now_before = time.time()
        st, raw, _ = call("POST", "/api/remote/watchdog/snooze", {"minutes": 30}, headers=headers)
        now_after = time.time()

        self.assertEqual(st, 200)
        data = json.loads(raw)
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("snoozed"))
        self.assertEqual(data.get("minutes"), 30.0)
        snooze_until = data.get("snooze_until")
        self.assertIsNotNone(snooze_until)

        expected_min = now_before + 1800.0 - 5.0
        expected_max = now_after + 1800.0 + 5.0
        self.assertGreaterEqual(snooze_until, expected_min)
        self.assertLessEqual(snooze_until, expected_max)


if __name__ == "__main__":
    unittest.main()
