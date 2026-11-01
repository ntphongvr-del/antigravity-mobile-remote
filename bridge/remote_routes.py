import os
import sys
import json
import time
import math
from urllib.parse import urlparse, parse_qs

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(BASE_DIR, "web")
ANDROID_DIR = os.path.join(BASE_DIR, "android")
sys.path.insert(0, BASE_DIR)

from bridge.pairing_manager import pairing_manager
from bridge.antigravity_sync import get_synced_antigravity_tree, get_conversation_history, dispatch_command_to_agent
from bridge.agent_watcher import agent_watcher, is_destructive_command

CURRENT_TUNNEL_STATE = {
    "tunnel_url": "",
    "remote_url": ""
}

def set_tunnel_url(url: str):
    CURRENT_TUNNEL_STATE["tunnel_url"] = url
    CURRENT_TUNNEL_STATE["remote_url"] = f"{url.rstrip('/')}/remote"

import re
import threading

CONVO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
TUNNEL_HEADERS = ("CF-Connecting-IP", "CF-Ray", "CF-IPCountry", "CF-Visitor", "X-Forwarded-For", "X-Real-IP", "Forwarded")

# Rate limit đơn giản trong RAM: tối đa N request / cửa sổ cho mỗi IP
RATE_LIMIT_MAX = 10
RATE_LIMIT_WINDOW = 60
_rate_lock = threading.Lock()
_rate_hits = {}

# Long-poll concurrent waiter caps (Item 5)
_waiter_lock = threading.Lock()
_total_waiters = 0
_device_waiters = {}
MAX_TOTAL_WAITERS = 32
MAX_DEVICE_WAITERS = 4


def is_local_request(handler) -> bool:
    """Chỉ chấp nhận request từ chính PC (127.0.0.1/::1) và KHÔNG đi qua Cloudflare tunnel."""
    try:
        addr = handler.client_address[0]
    except Exception:
        return False
    if addr not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return False
    for h in TUNNEL_HEADERS:
        if handler.headers.get(h):
            return False
    return True


def client_ip(handler) -> str:
    return handler.headers.get("CF-Connecting-IP") or handler.client_address[0]


def rate_limited(handler, bucket: str) -> bool:
    key = (bucket, client_ip(handler))
    now = time.time()
    with _rate_lock:
        hits = [t for t in _rate_hits.get(key, []) if now - t < RATE_LIMIT_WINDOW]
        if len(hits) >= RATE_LIMIT_MAX:
            _rate_hits[key] = hits
            return True
        hits.append(now)
        _rate_hits[key] = hits
        if len(_rate_hits) > 10000:
            _rate_hits.clear()
    return False


def get_bearer_token(handler, body=None) -> str:
    auth = handler.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if body and isinstance(body, dict):
        return str(body.get("session_token", "") or "")
    return ""


def require_session(handler, body=None):
    dev = pairing_manager.validate_session(get_bearer_token(handler, body))
    if not dev:
        handler.respond_json({"success": False, "error": "Thiết bị chưa được ghép nối hoặc phiên đã hết hạn. Vui lòng kết nối lại!"}, status=401)
    return dev


def deny_non_local(handler) -> bool:
    if is_local_request(handler):
        return False
    handler.respond_json({"success": False, "error": "Forbidden: endpoint chỉ dùng được trên chính PC."}, status=403)
    return True


def handle_remote_get(handler, path):
    """Xử lý các request GET cho Remote Host"""
    parsed = urlparse(path)
    raw_path = parsed.path
    base_path = raw_path.rstrip("/") if raw_path != "/" else "/"
    qs = parse_qs(parsed.query)

    if base_path in ["/api/remote/tunnel/info", "/api/remote/tunnel"]:
        if deny_non_local(handler):
            return True
        from bridge.app_platform import is_antigravity_ide_running
        handler.respond_json({
            "success": True,
            "tunnel_url": CURRENT_TUNNEL_STATE["tunnel_url"],
            "remote_url": CURRENT_TUNNEL_STATE["remote_url"],
            "antigravity_detected": is_antigravity_ide_running()
        })
        return True

    elif base_path == "/api/host/startup":
        if deny_non_local(handler):
            return True
        from bridge.app_platform import get_startup_status
        st_res = get_startup_status()
        handler.respond_json({"success": True, "startup_enabled": st_res.get("enabled", False), **st_res})
        return True

    elif base_path in ["/api/remote/pc/pending-requests", "/api/remote/pairing/pending"]:
        # Endpoint dành cho PC (local-only): Xem mã code của các email đang yêu cầu
        if deny_non_local(handler):
            return True
        connected = pairing_manager.list_devices_public()
        handler.respond_json({
            "success": True,
            "pending_requests": pairing_manager.get_pc_pending_codes(),
            "connected_devices": connected,
            "paired_devices": connected
        })
        return True

    elif base_path == "/api/remote/conversations":
        if not require_session(handler):
            return True
        tree = get_synced_antigravity_tree()
        with agent_watcher.lock:
            tree["states"] = dict(agent_watcher.conversation_states)
        handler.respond_json({"success": True, "data": tree})
        return True

    elif base_path == "/api/remote/events":
        dev = require_session(handler)
        if not dev:
            return True
        since_id = qs.get("since", [""])[0]
        raw_timeout = qs.get("timeout", ["20"])[0]
        try:
            timeout_sec = float(raw_timeout)
            if not math.isfinite(timeout_sec) or timeout_sec < 0 or timeout_sec > 60:
                handler.respond_json({"success": False, "error": "Invalid or non-finite timeout"}, status=400)
                return True
        except (ValueError, TypeError):
            handler.respond_json({"success": False, "error": "Invalid timeout parameter"}, status=400)
            return True

        waiter_key = dev.get("device_id") or dev.get("email") or client_ip(handler)
        global _total_waiters
        with _waiter_lock:
            if _total_waiters >= MAX_TOTAL_WAITERS or _device_waiters.get(waiter_key, 0) >= MAX_DEVICE_WAITERS:
                handler.respond_json({"success": False, "error": "Too many concurrent event waiters"}, status=429)
                return True
            _total_waiters += 1
            _device_waiters[waiter_key] = _device_waiters.get(waiter_key, 0) + 1

        try:
            events = agent_watcher.get_events_since(since_id, timeout=timeout_sec)
            handler.respond_json({"success": True, "events": events})
        finally:
            with _waiter_lock:
                _total_waiters -= 1
                _device_waiters[waiter_key] -= 1
                if _device_waiters[waiter_key] <= 0:
                    del _device_waiters[waiter_key]
        return True

    elif base_path == "/api/remote/pending":
        if not require_session(handler):
            return True
        pending_list = agent_watcher.get_pending_approvals()
        handler.respond_json({"success": True, "pending": pending_list})
        return True

    elif base_path == "/api/remote/watchdog/settings":
        if not require_session(handler):
            return True
        handler.respond_json({
            "success": True,
            "settings": agent_watcher.watchdog.get_settings(),
            "is_snoozed": agent_watcher.watchdog.is_snoozed(),
            "snooze_until": agent_watcher.watchdog.snooze_until
        })
        return True

    elif base_path == "/api/remote/watchdog/alerts":
        if not require_session(handler):
            return True
        alerts = list(agent_watcher.watchdog.active_alerts.values())
        handler.respond_json({
            "success": True,
            "alerts": alerts,
            "is_snoozed": agent_watcher.watchdog.is_snoozed()
        })
        return True

    elif base_path == "/api/remote/conversation/history":
        if not require_session(handler):
            return True
        cid = qs.get("id", [""])[0]
        if not cid or not CONVO_ID_RE.match(cid):
            handler.respond_json({"success": False, "error": "conversation_id không hợp lệ"}, status=400)
            return True
        hist = get_conversation_history(cid, limit=20)
        handler.respond_json({"success": True, "conversation_id": cid, "messages": hist})
        return True

    elif base_path == "/api/remote/commands/logs":
        # Cho phép màn hình PC (local) hoặc thiết bị đã ghép nối
        if not is_local_request(handler) and not require_session(handler):
            return True
        app_data = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), ".gemini", "antigravity")
        log_file = os.path.join(app_data, "remote_dispatched_commands.json")
        logs = []
        if os.path.exists(log_file):
            try:
                with open(log_file, "r", encoding="utf-8") as f:
                    logs = json.load(f)
            except Exception:
                logs = []
        handler.respond_json({"success": True, "logs": logs[:20]})
        return True

    elif base_path in ["/download/apk", "/download/apk/", "/Antigravity_Remote.apk"]:
        from bridge.app_platform import get_app_dir
        candidates = [
            os.path.join(ANDROID_DIR, "Antigravity_Remote.apk"),
            os.path.join(BASE_DIR, "Antigravity_Remote.apk"),
            os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), "android", "Antigravity_Remote.apk"),
            os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), "Antigravity_Remote.apk"),
            os.path.join(get_app_dir(), "Antigravity_Remote.apk"),
        ]
        apk_path = next((p for p in candidates if os.path.exists(p)), None)
        if apk_path and os.path.exists(apk_path):
            handler.send_response(200)
            handler.send_header("Content-Type", "application/vnd.android.package-archive")
            handler.send_header("Content-Disposition", 'attachment; filename="Antigravity_Remote.apk"')
            handler.send_header("Content-Length", str(os.path.getsize(apk_path)))
            handler.end_headers()
            with open(apk_path, "rb") as f:
                handler.wfile.write(f.read())
            return True
        else:
            handler.respond_json({
                "success": False,
                "error": "APK not bundled. Please download Antigravity_Remote.apk from GitHub Releases."
            }, status=404)
            return True

    elif base_path == "/remote" or base_path == "/remote/":
        # Giao diện App điện thoại
        html_file = os.path.join(WEB_DIR, "mobile_app.html")
        if not os.path.exists(html_file):
            html_file = os.path.join(os.path.dirname(__file__), "mobile_app.html")
        if os.path.exists(html_file):
            handler.send_response(200)
            handler.send_header("Content-Type", "text/html; charset=utf-8")
            handler.end_headers()
            with open(html_file, "rb") as f:
                handler.wfile.write(f.read())
            return True

    elif base_path == "/remote/marked.min.js":
        marked_file = os.path.join(WEB_DIR, "marked.min.js")
        if not os.path.exists(marked_file):
            marked_file = os.path.join(os.path.dirname(__file__), "marked.min.js")
        if os.path.exists(marked_file):
            handler.send_response(200)
            handler.send_header("Content-Type", "application/javascript; charset=utf-8")
            handler.end_headers()
            with open(marked_file, "rb") as f:
                handler.wfile.write(f.read())
            return True

    elif base_path == "/host" or base_path == "/host/":
        if deny_non_local(handler):
            return True
        # Giao diện quản lý hiển thị Mã Ghép Nối trên màn hình PC của bạn
        host_html = os.path.join(WEB_DIR, "host_manager.html")
        if not os.path.exists(host_html):
            host_html = os.path.join(os.path.dirname(__file__), "host_manager.html")
        if os.path.exists(host_html):
            handler.send_response(200)
            handler.send_header("Content-Type", "text/html; charset=utf-8")
            handler.end_headers()
            with open(host_html, "rb") as f:
                handler.wfile.write(f.read())
            return True

    return False

def handle_remote_post(handler, path, body):
    path = path.rstrip("/") if path != "/" else "/"
    """Xử lý các request POST cho Remote Host"""
    if path == "/api/remote/pairing/request-code":
        if rate_limited(handler, "pairing"):
            handler.respond_json({"success": False, "error": "Quá nhiều yêu cầu, thử lại sau 1 phút."}, status=429)
            return True
        res = pairing_manager.request_pairing_from_mobile(body.get("email", ""), body.get("device_name", ""), body.get("id_token", ""))
        handler.respond_json(res)
        return True

    elif path == "/api/remote/pairing/verify":
        if rate_limited(handler, "pairing"):
            handler.respond_json({"success": False, "error": "Quá nhiều yêu cầu, thử lại sau 1 phút."}, status=429)
            return True
        res = pairing_manager.verify_and_pair_from_mobile(body.get("email", ""), body.get("code", ""), body.get("device_name", ""))
        handler.respond_json(res)
        return True

    elif path == "/api/remote/agent/command":
        dev = require_session(handler, body)
        if not dev:
            return True
        cid = str(body.get("conversation_id", "") or "")
        prompt = str(body.get("prompt", "") or "")
        image_base64 = body.get("image_base64", "") or ""
        image_name = str(body.get("image_name", "image.png") or "image.png")
        if not cid or (not prompt and not image_base64):
            handler.respond_json({"success": False, "error": "Thiếu conversation_id hoặc nội dung lệnh"}, status=400)
            return True
        if not CONVO_ID_RE.match(cid):
            handler.respond_json({"success": False, "error": "conversation_id không hợp lệ"}, status=400)
            return True
        res = dispatch_command_to_agent(cid, prompt, dev.get("email", ""), image_base64=image_base64, image_name=image_name)
        handler.respond_json(res)
        return True

    # 3. STOP CASCADE
    elif path == "/api/remote/agent/stop":
        dev = require_session(handler, body)
        if not dev:
            return True
        cid = str(body.get("conversation_id", "") or "")
        if not cid or not CONVO_ID_RE.match(cid):
            handler.respond_json({"success": False, "error": "conversation_id không hợp lệ"}, status=400)
            return True
        ok, msg = agent_watcher.stop_cascade(cid)
        handler.respond_json({"success": ok, "message": msg}, status=200 if ok else 500)
        return True

    elif path == "/api/remote/watchdog/settings":
        if not require_session(handler, body):
            return True
        new_settings = body.get("settings", {}) if isinstance(body, dict) else {}
        agent_watcher.watchdog.update_settings(new_settings)
        handler.respond_json({"success": True, "settings": agent_watcher.watchdog.settings})
        return True

    elif path == "/api/remote/watchdog/snooze":
        if not require_session(handler, body):
            return True
        minutes = 30.0
        if isinstance(body, dict):
            if "minutes" in body:
                try:
                    minutes = float(body["minutes"])
                except (ValueError, TypeError):
                    minutes = 30.0
            elif "duration" in body:
                try:
                    minutes = float(body["duration"]) / 60.0
                except (ValueError, TypeError):
                    minutes = 30.0
        minutes = max(1.0, min(minutes, 240.0))
        agent_watcher.watchdog.snooze(minutes=minutes)
        handler.respond_json({
            "success": True,
            "snoozed": True,
            "minutes": minutes,
            "snooze_until": agent_watcher.watchdog.snooze_until
        })
        return True

    # 4. APPROVE / REJECT PENDING ACTIONS
    elif path.startswith("/api/remote/pending/") and (path.endswith("/approve") or path.endswith("/reject")):
        dev = require_session(handler, body)
        if not dev:
            return True
        parts = path.strip("/").split("/")
        if len(parts) == 5:
            pending_id = parts[3]
            action = parts[4]
            if not re.fullmatch(r"^[A-Za-z0-9_-]{1,64}$", pending_id):
                handler.respond_json({"success": False, "error": "Invalid pending_id format"}, status=400)
                return True

            device_id = dev.get("device_id", "")
            if action == "approve":
                confirm_dest = bool(body.get("confirm_destructive", False)) if isinstance(body, dict) else False
                ok, msg, status_code = agent_watcher.approve_pending(pending_id, device_id, confirm_destructive=confirm_dest)
            else:
                ok, msg, status_code = agent_watcher.reject_pending(pending_id, device_id)
            handler.respond_json({"success": ok, "message": msg}, status=status_code)
            return True

    elif path in ["/api/remote/pc/revoke", "/api/remote/device/revoke"]:
        if deny_non_local(handler):
            return True
        ok = pairing_manager.revoke_device(device_id=str(body.get("device_id", "") or ""), email=str(body.get("email", "") or ""))
        handler.respond_json({"success": ok, "message": "Đã ngắt kết nối thiết bị" if ok else "Không tìm thấy thiết bị"})
        return True

    elif path == "/api/remote/pc/approve":
        if deny_non_local(handler):
            return True
        ok = pairing_manager.approve_from_pc(str(body.get("email", "")))
        handler.respond_json({"success": ok})
        return True

    elif path == "/api/host/startup":
        if deny_non_local(handler):
            return True
        enabled = bool(body.get("enabled", False)) if isinstance(body, dict) else False
        from bridge.app_platform import set_startup_status, get_startup_status
        ok = set_startup_status(enabled)
        st = get_startup_status()
        st["success"] = ok
        handler.respond_json(st)
        return True

    return False
