import os
import sys
import json
import time
import re
import uuid
import glob
import threading
import ssl
import urllib.request
import math

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from bridge.rpc_client import get_live_language_server_rpc
from bridge.watchdog import RoboDogWatchdog

# Patterns to detect destructive / high-risk commands
DESTRUCTIVE_PATTERNS = [
    r"\bRemove-Item\b",
    r"\brmdir\b",
    r"\brd\s+.*(/s|\\s)",
    r"\bdel\b",
    r"\brm\s+",
    r"\bformat\s+",
    r"\bgit\s+clean\s+.*-f",
    r"\bgit\s+push\s+.*--force",
    r"\bgit\s+reset\s+--hard",
    r"\bmkfs\b",
    r"\bshutdown\b",
    r"\bchmod\s+.*-[a-zA-Z]*R",
    r"\bchown\s+.*-[a-zA-Z]*R",
    r"(curl|wget)\s+.*\|\s*(ba|z)?sh",
    r"\bdrop\s+table\b",
    r"\bdrop\s+database\b",
]

def is_destructive_command(command) -> bool:
    if not command or not isinstance(command, str):
        return False
    cmd_lower = command.lower().strip()
    return any(bool(re.search(p, cmd_lower, re.IGNORECASE)) for p in DESTRUCTIVE_PATTERNS)

def _read_transcript_tail(file_path: str, max_bytes: int = 65536) -> list:
    """Reads only the tail of the transcript file (seek from end), parsing JSON lines."""
    try:
        size = os.path.getsize(file_path)
        if size == 0:
            return []
        with open(file_path, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                # Discard the first potentially truncated line
                f.readline()
            data = f.read().decode("utf-8", errors="ignore")

        lines = [line.strip() for line in data.splitlines() if line.strip()]
        result = []
        for line in lines:
            try:
                result.append(json.loads(line))
            except Exception:
                pass
        return result
    except Exception:
        return []

class AgentWatcher:
    def __init__(self):
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.events = []  # list of event dicts
        self.pending_approvals = {}  # pending_id -> unified approval dict
        self.conversation_states = {}  # conversation_id -> status str
        self._last_step_hashes = {}  # conversation_id -> last inspected step signature
        self._last_step_indices = {}  # conversation_id -> max step_index seen
        self._recent_event_dedupe = {}  # (cid, type, step_idx) -> timestamp
        self.watchdog = RoboDogWatchdog()
        self._running = False
        self._watcher_thread = None

    def start(self):
        with self.lock:
            if self._running:
                return
            self._running = True
            self._watcher_thread = threading.Thread(target=self._watch_loop, daemon=True)
            self._watcher_thread.start()

    def stop(self):
        with self.lock:
            self._running = False
            self.cond.notify_all()

    def _prune_expired_items(self):
        """Prunes pending approvals older than 1 hour and old dedupe keys."""
        now = time.time()
        expired_ids = [
            pid for pid, item in self.pending_approvals.items()
            if now - item.get("created_at", now) > 3600
        ]
        for pid in expired_ids:
            del self.pending_approvals[pid]

        # Prune dedupe keys older than 60s
        expired_keys = [k for k, t in self._recent_event_dedupe.items() if now - t > 60]
        for k in expired_keys:
            del self._recent_event_dedupe[k]

    def emit_event(self, convo_id: str, event_type: str, title: str, summary: str,
                   pending_id: str = "", command: str = "", step_index: int = 0, is_destructive: bool = False):
        with self.lock:
            self._prune_expired_items()

            # Event deduplication
            dedupe_key = (convo_id, event_type, step_index, str(command)[:50])
            now = time.time()
            if dedupe_key in self._recent_event_dedupe and (now - self._recent_event_dedupe[dedupe_key] < 10.0):
                return None
            self._recent_event_dedupe[dedupe_key] = now

            evt_id = f"evt_{int(now * 1000)}_{uuid.uuid4().hex[:6]}"
            evt = {
                "event_id": evt_id,
                "conversation_id": convo_id,
                "type": event_type,  # done | approval_needed | error
                "title": str(title)[:100],
                "summary": str(summary)[:300],
                "pending_id": str(pending_id) if pending_id else "",
                "command": str(command)[:500] if command else "",
                "step_index": step_index,
                "is_destructive": bool(is_destructive),
                "alert_type": str(command)[:50] if event_type == "watchdog_alert" else "",
                "created_at": now
            }
            self.events.append(evt)
            if len(self.events) > 200:
                self.events = self.events[-200:]
            self.cond.notify_all()
            return evt

    def get_events_since(self, since_id: str = "", timeout: float = 25.0) -> list:
        deadline = time.time() + min(max(timeout, 0.0), 30.0)
        with self.lock:
            while True:
                if not since_id:
                    if self.events:
                        return list(self.events[-20:])
                else:
                    found_idx = -1
                    for i, e in enumerate(self.events):
                        if e["event_id"] == since_id:
                            found_idx = i
                            break
                    if found_idx != -1 and found_idx < len(self.events) - 1:
                        return list(self.events[found_idx + 1:])
                    elif found_idx == -1 and self.events:
                        return list(self.events[-10:])

                remaining = deadline - time.time()
                if remaining <= 0:
                    return []
                self.cond.wait(timeout=remaining)

    def get_pending_approvals(self, conversation_ids: list = None) -> list:
        with self.lock:
            self._prune_expired_items()
            res = []
            for item in self.pending_approvals.values():
                if item.get("status") == "pending":
                    if conversation_ids is None or item.get("conversation_id") in conversation_ids:
                        res.append(dict(item))
            return res

    def approve_pending(self, pending_id: str, device_id: str = "", confirm_destructive: bool = False) -> tuple:
        """Approves a pending action. Never holds self.lock during network calls."""
        with self.lock:
            self._prune_expired_items()
            item = self.pending_approvals.get(pending_id)
            if not item or item.get("status") != "pending":
                return False, "Pending approval not found or no longer pending", 409

            cid = item["conversation_id"]
            cur_state = self.conversation_states.get(cid, "done")
            # Only send when agent is in waiting state, never mid-run
            if cur_state != "waiting_approval":
                return False, "Agent is not currently waiting for approval", 409

            # Check if step has moved past
            item_step = item.get("step_index", 0)
            max_seen_step = self._last_step_indices.get(cid, item_step)
            if max_seen_step > item_step:
                item["status"] = "stale"
                return False, "Step has expired and moved past (409 Stale Step)", 409

            # Enforce destructive confirmation server-side
            if item.get("is_destructive") and not confirm_destructive:
                return False, "Destructive command requires explicit confirmation (confirm_destructive: true)", 428

            # Mark as approved while still in lock
            item["status"] = "approved"
            item["approved_by"] = device_id
            cmd_text = item.get("command", "") or "Approve"
            step_idx = item.get("step_index", 0)

        # Network RPC calls executed OUTSIDE self.lock
        rpc_ok = self._send_step_approval_rpc(cid, step_idx, True)
        fallback_ok = False
        err_msg = ""
        if not rpc_ok:
            # Fallback to sending user continuation message when waiting
            from bridge.antigravity_sync import send_user_message_to_agent
            reply_msg = f"User approved action from mobile: {cmd_text}"
            res = send_user_message_to_agent(cid, reply_msg)
            if isinstance(res, tuple):
                fallback_ok, err_msg = res[0], str(res[1])
            elif isinstance(res, dict):
                fallback_ok = res.get("success", False)
                err_msg = str(res.get("error", ""))
            else:
                fallback_ok = bool(res)

        if not rpc_ok and not fallback_ok:
            with self.lock:
                if pending_id in self.pending_approvals:
                    self.pending_approvals[pending_id]["status"] = "pending"
                    self.pending_approvals[pending_id].pop("approved_by", None)
            return False, f"Failed to dispatch approval: {err_msg or 'RPC and fallback calls failed'}", 502

        self._log_command(cid, f"[APPROVED] {cmd_text}", device_id)
        return True, "Action approved successfully", 200

    def reject_pending(self, pending_id: str, device_id: str = "") -> tuple:
        """Rejects a pending action. Never holds self.lock during network calls."""
        with self.lock:
            self._prune_expired_items()
            item = self.pending_approvals.get(pending_id)
            if not item or item.get("status") != "pending":
                return False, "Pending approval not found or no longer pending", 409

            cid = item["conversation_id"]
            cur_state = self.conversation_states.get(cid, "done")
            if cur_state != "waiting_approval":
                return False, "Agent is not currently waiting for approval", 409

            item_step = item.get("step_index", 0)
            max_seen_step = self._last_step_indices.get(cid, item_step)
            if max_seen_step > item_step:
                item["status"] = "stale"
                return False, "Step has expired and moved past (409 Stale Step)", 409

            item["status"] = "rejected"
            item["rejected_by"] = device_id
            cmd_text = item.get("command", "") or "Action"
            step_idx = item.get("step_index", 0)

        # Network RPC calls executed OUTSIDE self.lock
        rpc_ok = self._send_step_approval_rpc(cid, step_idx, False)
        fallback_ok = False
        err_msg = ""
        if not rpc_ok:
            from bridge.antigravity_sync import send_user_message_to_agent
            reply_msg = f"User rejected action from mobile: {cmd_text}"
            res = send_user_message_to_agent(cid, reply_msg)
            if isinstance(res, tuple):
                fallback_ok, err_msg = res[0], str(res[1])
            elif isinstance(res, dict):
                fallback_ok = res.get("success", False)
                err_msg = str(res.get("error", ""))
            else:
                fallback_ok = bool(res)

        if not rpc_ok and not fallback_ok:
            with self.lock:
                if pending_id in self.pending_approvals:
                    self.pending_approvals[pending_id]["status"] = "pending"
                    self.pending_approvals[pending_id].pop("rejected_by", None)
            return False, f"Failed to dispatch rejection: {err_msg or 'RPC and fallback calls failed'}", 502

        self._log_command(cid, f"[REJECTED] {cmd_text}", device_id)
        return True, "Action rejected successfully", 200

    def _send_step_approval_rpc(self, cid: str, step_idx: int, is_approve: bool) -> bool:
        """Attempts the verified HandleCascadeUserInteraction Connect-RPC step approval."""
        port, csrf = get_live_language_server_rpc()
        if not port or not csrf:
            return False

        url = f"https://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/HandleCascadeUserInteraction"
        headers = {
            "Content-Type": "application/json",
            "X-Codeium-Csrf-Token": csrf,
            "Connect-Protocol-Version": "1"
        }
        payload = json.dumps({
            "cascadeId": cid,
            "interaction": {
                "stepIndex": step_idx,
                "approvalInteraction": {
                    "confirm": is_approve
                }
            }
        }).encode("utf-8")
        ctx = ssl._create_unverified_context()
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=5) as res:
                return res.status == 200
        except Exception:
            return False

    def stop_cascade(self, conversation_id: str) -> tuple:
        """Stops the active cascade via CancelCascadeInvocation Connect-RPC without holding lock."""
        port, csrf = get_live_language_server_rpc()
        if not port or not csrf:
            return False, "Antigravity Language Server not detected"

        url = f"https://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/CancelCascadeInvocation"
        headers = {
            "Content-Type": "application/json",
            "X-Codeium-Csrf-Token": csrf,
            "Connect-Protocol-Version": "1"
        }
        payload = json.dumps({"cascadeId": conversation_id}).encode("utf-8")
        ctx = ssl._create_unverified_context()
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

        # Network call outside lock
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=5) as res:
                pass
        except Exception as e:
            return False, f"Failed to cancel cascade: {e}"

        with self.lock:
            self.conversation_states[conversation_id] = "done"
            for p in self.pending_approvals.values():
                if p.get("conversation_id") == conversation_id and p.get("status") == "pending":
                    p["status"] = "stale"
            self.emit_event(conversation_id, "done", "Agent Stopped", "Execution stopped by user from mobile.")
        return True, "Cascade cancelled successfully"

    def _log_command(self, cid: str, text: str, device_id: str):
        app_data = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), ".gemini", "antigravity")
        log_file = os.path.join(app_data, "remote_dispatched_commands.json")
        try:
            logs = []
            if os.path.exists(log_file):
                with open(log_file, "r", encoding="utf-8") as f:
                    logs = json.load(f)
            logs.insert(0, {
                "timestamp": time.strftime("%H:%M:%S %d/%m/%Y"),
                "conversation_id": cid,
                "agent_name": "Mobile User",
                "user_email": device_id or "mobile_device",
                "prompt": text,
                "reply": "Dispatched via approval API"
            })
            with open(log_file, "w", encoding="utf-8") as f:
                json.dump(logs[:50], f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _watch_loop(self):
        while self._running:
            try:
                self._poll_conversations()
            except Exception:
                pass
            time.sleep(2.0)

    def _poll_conversations(self):
        brain_root = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), ".gemini", "antigravity", "brain")
        if not os.path.exists(brain_root):
            return

        pattern = os.path.join(brain_root, "*", ".system_generated", "logs", "transcript.jsonl")
        transcripts = glob.glob(pattern)

        for tpath in transcripts:
            try:
                convo_id = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(tpath))))
                if time.time() - os.path.getmtime(tpath) > 86400:
                    continue

                # Read only tail of file (seek from end)
                tail_entries = _read_transcript_tail(tpath, max_bytes=65536)
                if not tail_entries:
                    continue

                last_entry = tail_entries[-1]
                step_idx = last_entry.get("step_index", 0)
                status = last_entry.get("status", "DONE")
                stype = last_entry.get("type", "")
                sig = f"{step_idx}:{status}:{stype}"

                with self.lock:
                    self._last_step_indices[convo_id] = max(self._last_step_indices.get(convo_id, 0), step_idx)

                    # Mark pending items stale if step has moved past
                    for p in self.pending_approvals.values():
                        if p.get("conversation_id") == convo_id and p.get("status") == "pending":
                            if step_idx > p.get("step_index", 0):
                                p["status"] = "stale"

                    old_sig = self._last_step_hashes.get(convo_id)
                    if sig == old_sig:
                        continue
                    self._last_step_hashes[convo_id] = sig

                    if status == "RUNNING":
                        self.conversation_states[convo_id] = "running"
                    elif status == "ERROR" or stype == "ERROR_MESSAGE":
                        self.conversation_states[convo_id] = "error"
                        content_sample = str(last_entry.get("content", "Agent encountered an error"))[:250]
                        self.emit_event(convo_id, "error", "Agent Error", content_sample, step_index=step_idx)
                    elif stype == "PLANNER_RESPONSE":
                        tool_calls = last_entry.get("tool_calls", [])
                        has_ask = any(t.get("name") in ["ask_question", "request_permission"] for t in tool_calls)
                        if has_ask or status == "WAITING_FOR_USER":
                            self.conversation_states[convo_id] = "waiting_approval"
                            action_name = tool_calls[0].get("name", "action") if tool_calls else "Question"
                            
                            # Extract actual command string instead of str(dict)
                            cmd_str = ""
                            if tool_calls:
                                args = tool_calls[0].get("args", {})
                                if isinstance(args, dict):
                                    cmd_str = (args.get("CommandLine") or args.get("command") or
                                               args.get("cmd") or args.get("instruction") or
                                               (f"File: {args.get('Path')}" if args.get("Path") else "") or
                                               str(args))
                                elif isinstance(args, str):
                                    cmd_str = args
                                else:
                                    cmd_str = str(args)

                            is_dest = is_destructive_command(cmd_str)
                            pending_id = f"pend_{step_idx}_{uuid.uuid4().hex[:6]}"
                            summary_text = f"Agent needs approval for {action_name}"

                            self.pending_approvals[pending_id] = {
                                "pending_id": pending_id,
                                "conversation_id": convo_id,
                                "step_index": step_idx,
                                "command": cmd_str[:500],
                                "summary": summary_text,
                                "is_destructive": is_dest,
                                "status": "pending",
                                "created_at": time.time()
                            }
                            self.emit_event(
                                convo_id,
                                "approval_needed",
                                "Approval Required",
                                summary_text,
                                pending_id=pending_id,
                                command=cmd_str,
                                step_index=step_idx,
                                is_destructive=is_dest
                            )
                        elif status == "DONE":
                            self.conversation_states[convo_id] = "done"
                            summary_text = str(last_entry.get("content", "Turn completed."))[:250]
                            self.emit_event(convo_id, "done", "Turn Finished", summary_text, step_index=step_idx)
                    elif status == "DONE" and stype == "GENERIC":
                        self.conversation_states[convo_id] = "running"

                    # Run watchdog analysis on current conversation
                    cur_st = self.conversation_states.get(convo_id, "running" if status == "RUNNING" else "done")
                    dog_alerts = self.watchdog.check_transcript_and_state(convo_id, cur_st, tail_entries)
                    for da in dog_alerts:
                        self.emit_event(convo_id, "watchdog_alert", "Cảnh báo Robo-Dog", da["reason"], command=da["type"])
            except Exception:
                pass

agent_watcher = AgentWatcher()
agent_watcher.start()
