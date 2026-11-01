import os
import sys
import unittest
import time
import json
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bridge.watchdog import RoboDogWatchdog


class TestRoboDogWatchdogUnit(unittest.TestCase):
    def setUp(self):
        self.wd = RoboDogWatchdog()

    def test_detect_cancelled(self):
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "Working on task", "created_at": "2026-11-01T10:00:00Z"},
            {"step_index": 2, "type": "GENERIC", "content": "User cancelled agent execution", "created_at": "2026-11-01T10:01:00Z"}
        ]
        alerts = self.wd.check_transcript_and_state("convo_test_1", "done", entries)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "cancelled")

    def test_detect_stalled(self):
        # 6 minutes ago
        past_time = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 360))
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "Processing data", "created_at": past_time}
        ]
        alerts = self.wd.check_transcript_and_state("convo_test_2", "running", entries)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "stalled")
        self.assertTrue("6" in alerts[0]["reason"] or "5" in alerts[0]["reason"])

    def test_detect_loop(self):
        # 3 identical tool calls within 10 steps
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
        self.assertIn("3", alerts[0]["reason"])

    def test_detect_waiting(self):
        # Pending approval created 3 minutes ago (> 2 min)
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
        # First check -> alert emitted
        a1 = self.wd.check_transcript_and_state("convo_debounce", "done", entries)
        self.assertEqual(len(a1), 1)

        # Immediate second check -> debounced (no alert)
        a2 = self.wd.check_transcript_and_state("convo_debounce", "done", entries)
        self.assertEqual(len(a2), 0)

    def test_snooze_suppresses_alerts(self):
        past_time = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 400))
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "Running task", "created_at": past_time}
        ]
        # Snooze for 30 minutes
        self.wd.snooze(30)
        alerts = self.wd.check_transcript_and_state("convo_snooze", "running", entries)
        self.assertEqual(len(alerts), 0)

    def test_toggles_suppress_alerts(self):
        # 1. Master toggle OFF
        self.wd.update_settings({"enabled": False})
        entries = [
            {"step_index": 1, "type": "GENERIC", "content": "User cancelled agent execution"}
        ]
        a_off = self.wd.check_transcript_and_state("convo_toggle_1", "done", entries)
        self.assertEqual(len(a_off), 0)

        # 2. Master ON, but cancelled alert type OFF
        self.wd.update_settings({"enabled": True, "alert_types": {"cancelled": False}})
        a_type_off = self.wd.check_transcript_and_state("convo_toggle_2", "done", entries)
        self.assertEqual(len(a_type_off), 0)

        # 3. Cancelled alert type ON -> alert fires
        self.wd.update_settings({"enabled": True, "alert_types": {"cancelled": True}})
        a_type_on = self.wd.check_transcript_and_state("convo_toggle_3", "done", entries)
        self.assertEqual(len(a_type_on), 1)


class TestWebMobilePart2Requirements(unittest.TestCase):
    """Verify HTML and JavaScript safety constraints for voice and watchdog."""

    def setUp(self):
        with open(os.path.join(ROOT, "web", "mobile_app.html"), "r", encoding="utf-8") as f:
            self.html = f.read()

    def test_voice_recognized_text_is_never_auto_sent(self):
        # Check that window.onSpeechResult exists and only prefills
        self.assertIn("window.onSpeechResult", self.html)
        idx = self.html.find("window.onSpeechResult = function(text)")
        self.assertNotEqual(idx, -1)
        func_slice = self.html[idx:idx+400]
        self.assertIn("promptInput", func_slice)
        self.assertNotIn("sendPrompt()", func_slice, "Voice handler must never call sendPrompt automatically!")

    def test_watchdog_continue_only_prefills(self):
        # Ensure handleRoboDogContinue only prefills 'continue' and never sends automatically
        self.assertIn("function handleRoboDogContinue()", self.html)
        idx = self.html.find("function handleRoboDogContinue()")
        self.assertNotEqual(idx, -1)
        func_slice = self.html[idx:idx+350]
        self.assertIn('input.value = "continue"', func_slice)
        self.assertNotIn("sendPrompt()", func_slice, "Continue button must never auto-send!")

    def test_watchdog_has_no_autonomous_approval_or_execution(self):
        # Watchdog must only alert, never approve or run commands by itself
        with open(os.path.join(ROOT, "bridge", "watchdog.py"), "r", encoding="utf-8") as f:
            code = f.read()
        self.assertNotIn("approve(", code)
        self.assertNotIn("execute(", code)
        self.assertNotIn("run_command", code)
        self.assertNotIn("send_message", code)


if __name__ == "__main__":
    unittest.main()
