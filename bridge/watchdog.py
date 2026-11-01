import time
import re
import json
import datetime

class RoboDogWatchdog:
    """
    RoboDogWatchdog: Watches agent transcript and execution state.
    Produces alert items only; NEVER acts (does not send messages, approve, or execute commands).
    """

    def __init__(self, debounce_seconds: float = 600.0, snooze_seconds: float = 1800.0):
        self.debounce_seconds = debounce_seconds  # 10 min
        self.snooze_seconds = snooze_seconds      # 30 min
        self.snooze_until = 0.0

        self.settings = {
            "master_enabled": True,
            "popup_enabled": True,
            "bark_enabled": False,
            "vibration_enabled": True,
            "notification_enabled": True,
            "alerts": {
                "cancelled": True,
                "stalled": True,
                "loop": True,
                "waiting": True
            }
        }

        # cid -> {"last_active_time": float, "last_step_index": int, "status": str}
        self.conversation_progress = {}

        # cid -> {"waiting_since": float}
        self.waiting_start = {}

        # (cid, alert_type) -> last_alert_time
        self.last_alert_times = {}

        # (cid, alert_type) -> alert_dict
        self.active_alerts = {}

    def update_settings(self, new_settings: dict):
        if not isinstance(new_settings, dict):
            return
        if "enabled" in new_settings:
            self.settings["master_enabled"] = bool(new_settings["enabled"])
        if "master_enabled" in new_settings:
            self.settings["master_enabled"] = bool(new_settings["master_enabled"])
        if "popup_enabled" in new_settings:
            self.settings["popup_enabled"] = bool(new_settings["popup_enabled"])
        if "bark_enabled" in new_settings:
            self.settings["bark_enabled"] = bool(new_settings["bark_enabled"])
        if "vibration_enabled" in new_settings:
            self.settings["vibration_enabled"] = bool(new_settings["vibration_enabled"])
        if "notifications_enabled" in new_settings:
            self.settings["notification_enabled"] = bool(new_settings["notifications_enabled"])
        if "notification_enabled" in new_settings:
            self.settings["notification_enabled"] = bool(new_settings["notification_enabled"])

        types_dict = new_settings.get("alert_types") or new_settings.get("alerts")
        if isinstance(types_dict, dict):
            for ak in ["cancelled", "stalled", "loop", "waiting"]:
                if ak in types_dict:
                    self.settings["alerts"][ak] = bool(types_dict[ak])

    def get_settings(self) -> dict:
        return {
            "enabled": self.settings["master_enabled"],
            "master_enabled": self.settings["master_enabled"],
            "popup_enabled": self.settings["popup_enabled"],
            "bark_enabled": self.settings["bark_enabled"],
            "vibration_enabled": self.settings["vibration_enabled"],
            "notifications_enabled": self.settings["notification_enabled"],
            "notification_enabled": self.settings["notification_enabled"],
            "alert_types": dict(self.settings["alerts"]),
            "alerts": dict(self.settings["alerts"])
        }

    def snooze(self, duration_minutes: float = None):
        """Snoozes alerts for the given duration in minutes (default 30 min)."""
        dur_sec = (duration_minutes * 60.0) if duration_minutes is not None else self.snooze_seconds
        self.snooze_until = time.time() + dur_sec

    def is_snoozed(self, now: float = None) -> bool:
        t = time.time() if now is None else now
        return t < self.snooze_until

    def _is_debounced(self, cid: str, alert_type: str, now: float) -> bool:
        key = (cid, alert_type)
        last_time = self.last_alert_times.get(key, 0.0)
        return (now - last_time) < self.debounce_seconds

    def _emit_alert(self, cid: str, alert_type: str, reason: str, now: float) -> dict:
        key = (cid, alert_type)
        self.last_alert_times[key] = now
        alert = {
            "alert_id": f"dog_{int(now * 1000)}_{alert_type}",
            "conversation_id": cid,
            "type": alert_type,
            "reason": reason,
            "created_at": now
        }
        self.active_alerts[key] = alert
        return alert

    def clear_condition(self, cid: str, alert_type: str):
        key = (cid, alert_type)
        if key in self.active_alerts:
            del self.active_alerts[key]

    def _parse_timestamp(self, val) -> float:
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str) and val.strip():
            try:
                # Handle ISO 8601 strings
                s = val.strip().replace("Z", "+00:00")
                dt = datetime.datetime.fromisoformat(s)
                return dt.timestamp()
            except Exception:
                pass
        return 0.0

    def check_transcript_and_state(self, cid: str, state: str, tail_entries: list, pending_items: dict = None, now: float = None) -> list:
        if now is None:
            if isinstance(pending_items, (int, float)):
                now = float(pending_items)
                pending_items = None
            else:
                now = time.time()

        if not self.settings["master_enabled"] or self.is_snoozed(now):
            return []

        alerts_to_emit = []
        if not tail_entries:
            tail_entries = []

        last_entry = tail_entries[-1] if tail_entries else {}
        step_idx = last_entry.get("step_index", 0)

        # -------------------------------------------------------------
        # 1. CANCELLED DETECTION
        # -------------------------------------------------------------
        cancelled_detected = False
        cancel_reason = ""
        for entry in tail_entries[-5:]:
            content = str(entry.get("content", ""))
            thinking = str(entry.get("thinking", ""))
            combined = content + " " + thinking
            if re.search(r"User cancelled agent execution|Task execution was cancelled|Cascade execution was cancelled|Cancelled by user", combined, re.IGNORECASE):
                cancelled_detected = True
                cancel_reason = "T?c v? ?? b? ng??i d?ng hu? b? (b? h?y)."
                break

        if cancelled_detected:
            if self.settings["alerts"].get("cancelled", True):
                if not self._is_debounced(cid, "cancelled", now):
                    alerts_to_emit.append(self._emit_alert(cid, "cancelled", cancel_reason, now))
        else:
            self.clear_condition(cid, "cancelled")

        # -------------------------------------------------------------
        # 2. STALLED DETECTION (> 5 min without new step while running)
        # -------------------------------------------------------------
        prev_prog = self.conversation_progress.get(cid)
        last_entry_ts = self._parse_timestamp(last_entry.get("created_at"))

        if prev_prog is None or prev_prog["last_step_index"] != step_idx:
            ref_time = last_entry_ts if last_entry_ts > 0 else now
            self.conversation_progress[cid] = {
                "last_active_time": ref_time,
                "last_step_index": step_idx,
                "status": state
            }
            # Check if historical entry already stalled
            if state == "running" and (now - ref_time) >= 300.0:
                elapsed_min = max(5, int((now - ref_time) // 60))
                if self.settings["alerts"].get("stalled", True):
                    if not self._is_debounced(cid, "stalled", now):
                        reason = f"Agent ?ang ch?y nh?ng ??ng im kh?ng c? b??c m?i h?n {elapsed_min} ph?t."
                        alerts_to_emit.append(self._emit_alert(cid, "stalled", reason, now))
            else:
                self.clear_condition(cid, "stalled")
        else:
            if state == "running":
                elapsed = now - prev_prog["last_active_time"]
                if elapsed >= 300.0:
                    elapsed_min = max(5, int(elapsed // 60))
                    if self.settings["alerts"].get("stalled", True):
                        if not self._is_debounced(cid, "stalled", now):
                            reason = f"Agent ?ang ch?y nh?ng ??ng im kh?ng c? b??c m?i h?n {elapsed_min} ph?t."
                            alerts_to_emit.append(self._emit_alert(cid, "stalled", reason, now))
            else:
                self.clear_condition(cid, "stalled")

        # -------------------------------------------------------------
        # 3. LOOP DETECTION (Same tool call or output repeated >= 3 times in 10 steps)
        # -------------------------------------------------------------
        recent_10 = tail_entries[-10:]
        signatures = []
        for e in recent_10:
            tc = e.get("tool_calls", [])
            if isinstance(tc, list):
                for call in tc:
                    if isinstance(call, dict):
                        fn = call.get("function") if isinstance(call.get("function"), dict) else {}
                        name = call.get("name") or fn.get("name") or call.get("tool_name") or "tool"
                        args = call.get("args") or fn.get("arguments") or call.get("parameters") or {}
                        if not isinstance(args, str):
                            args = json.dumps(args, sort_keys=True)
                        signatures.append((str(name), str(args)))
            content_str = str(e.get("content", "")).strip()
            if content_str and len(content_str) < 300:
                signatures.append(("output", content_str))

        loop_found = False
        loop_name = ""
        if len(signatures) >= 3:
            counts = {}
            for sig in signatures:
                counts[sig] = counts.get(sig, 0) + 1
                if counts[sig] >= 3:
                    loop_found = True
                    loop_name = sig[0] or "tool"
                    break

        if loop_found:
            if self.settings["alerts"].get("loop", True):
                if not self._is_debounced(cid, "loop", now):
                    reason = f"Ph?t hi?n Agent l?p l?i l?nh {loop_name} l?p l?i 3 l?n li?n ti?p."
                    alerts_to_emit.append(self._emit_alert(cid, "loop", reason, now))
        else:
            self.clear_condition(cid, "loop")

        # -------------------------------------------------------------
        # 4. WAITING DETECTION (Approval / user input pending > 2 min)
        # -------------------------------------------------------------
        is_waiting = (state == "waiting_approval")
        waiting_since = None

        if pending_items and isinstance(pending_items, dict):
            for pid, pdata in pending_items.items():
                if isinstance(pdata, dict):
                    p_cid = pdata.get("conversation_id", "")
                    if not p_cid or p_cid == cid:
                        is_waiting = True
                        p_time = self._parse_timestamp(pdata.get("created_at"))
                        if p_time > 0:
                            waiting_since = p_time
                            break

        if is_waiting:
            if cid not in self.waiting_start:
                self.waiting_start[cid] = waiting_since if waiting_since else now
            wait_elapsed = now - self.waiting_start[cid]
            if wait_elapsed >= 120.0:
                elapsed_min = max(2, int(wait_elapsed // 60))
                if self.settings["alerts"].get("waiting", True):
                    if not self._is_debounced(cid, "waiting", now):
                        reason = f"?ang ch? duy?t l?nh h?n {elapsed_min} ph?t."
                        alerts_to_emit.append(self._emit_alert(cid, "waiting", reason, now))
        else:
            if cid in self.waiting_start:
                del self.waiting_start[cid]
            self.clear_condition(cid, "waiting")

        return alerts_to_emit
