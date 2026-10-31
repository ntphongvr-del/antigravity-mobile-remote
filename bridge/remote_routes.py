import os
import sys
import json
import time
import re
import collections
import threading
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(BASE_DIR, "web")
ANDROID_DIR = os.path.join(BASE_DIR, "android")
sys.path.insert(0, BASE_DIR)

from bridge.pairing_manager import pairing_manager, is_valid_email
from bridge.antigravity_sync import get_synced_antigravity_tree, get_conversation_history, dispatch_command_to_agent

CURRENT_TUNNEL_STATE = {
    "tunnel_url": "",
    "remote_url": ""
}

def set_tunnel_url(url: str):
    CURRENT_TUNNEL_STATE["tunnel_url"] = url
    CURRENT_TUNNEL_STATE["remote_url"] = f"{url.rstrip('/')}/remote"

def get_tunnel_url() -> str:
    return CURRENT_TUNNEL_STATE.get("tunnel_url", "")

# Strict conversation ID regex: ^[A-Za-z0-9_-]{1,128}$
CONVERSATION_ID_REGEX = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

def is_valid_conversation_id(cid: str) -> bool:
    if not cid or not isinstance(cid, str):
        return False
    return bool(CONVERSATION_ID_REGEX.match(cid.strip()))

# Per-IP Rate Limiting (10 requests per minute) for pairing endpoints
_IP_RATE_LIMITS = collections.defaultdict(list)
_RATE_LIMIT_LOCK = threading.Lock()
MAX_PAIRING_REQUESTS_PER_MIN = 10

def get_client_ip(handler) -> str:
    """Extracts client IP, prioritizing CF-Connecting-IP over X-Forwarded-For and socket address."""
    cf_ip = handler.headers.get("CF-Connecting-IP") or handler.headers.get("cf-connecting-ip")
    if cf_ip:
        return cf_ip.strip()
    x_forwarded = handler.headers.get("X-Forwarded-For") or handler.headers.get("x-forwarded-for")
    if x_forwarded:
        return x_forwarded.split(",")[0].strip()
    if hasattr(handler, "client_address") and handler.client_address:
        return handler.client_address[0]
    return "127.0.0.1"

def check_ip_rate_limit(ip: str) -> bool:
    """Returns True if within rate limit (max 10 requests / 60 seconds per IP), False if exceeded."""
    now = time.time()
    cutoff = now - 60.0
    with _RATE_LIMIT_LOCK:
        history = [ts for ts in _IP_RATE_LIMITS[ip] if ts > cutoff]
        if len(history) >= MAX_PAIRING_REQUESTS_PER_MIN:
            _IP_RATE_LIMITS[ip] = history
            return False
        history.append(now)
        _IP_RATE_LIMITS[ip] = history
        return True

def is_local_request(handler):
    """
    Xác minh request có thực sự bắt nguồn từ máy tính PC cục bộ (Localhost) hay không.
    Ngăn chặn tuyệt đối việc kẻ tấn công gọi các endpoint quản trị (/host, pending-requests, revoke) qua Cloudflare Tunnel!
    """
    client_ip = handler.client_address[0] if hasattr(handler, "client_address") and handler.client_address else ""
    is_loopback = client_ip in ["127.0.0.1", "::1", "localhost"]

    cf_ray = handler.headers.get("CF-Ray") or handler.headers.get("cf-ray")
    cf_connecting_ip = handler.headers.get("CF-Connecting-IP") or handler.headers.get("cf-connecting-ip")
    x_forwarded_for = handler.headers.get("X-Forwarded-For") or handler.headers.get("x-forwarded-for")

    if cf_ray or cf_connecting_ip or (x_forwarded_for and not is_loopback):
        return False

    return is_loopback

def extract_session_token(handler):
    """
    Trích xuất session token ưu tiên từ Header 'X-Session-Token' hoặc 'Authorization: Bearer <token>'
    """
    token = handler.headers.get("X-Session-Token") or handler.headers.get("x-session-token")
    if token:
        return token.strip()
    auth_header = handler.headers.get("Authorization") or handler.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""

def handle_remote_get(handler, path):
    """Xử lý các request GET cho Remote Host"""
    parsed = urlparse(path)
    base_path = parsed.path
    qs = parse_qs(parsed.query)

    # 1. PC-ONLY ENDPOINTS (Chỉ máy PC localhost mới được xem, chặn 100% qua Tunnel)
    if base_path in ["/api/remote/pc/pending-requests", "/api/remote/pairing/pending"]:
        if not is_local_request(handler):
            handler.respond_json({
                "success": False,
                "error": "Access Denied: Endpoint này chỉ cho phép truy cập trực tiếp từ máy PC cục bộ."
            }, status=403)
            return True

        requests_list = pairing_manager.get_pc_pending_codes()
        safe_connected = pairing_manager.get_connected_devices_public()
        handler.respond_json({
            "success": True,
            "pending_requests": requests_list,
            "connected_devices": safe_connected,
            "paired_devices": safe_connected
        })
        return True

    elif base_path in ["/api/remote/tunnel/info", "/api/remote/tunnel"]:
        if not is_local_request(handler):
            handler.respond_json({"success": False, "error": "Forbidden: Local access only"}, status=403)
            return True
        handler.respond_json({
            "success": True,
            "tunnel_url": CURRENT_TUNNEL_STATE["tunnel_url"],
            "remote_url": CURRENT_TUNNEL_STATE["remote_url"]
        })
        return True

    elif base_path == "/host" or base_path == "/host/":
        # Giao diện Host Manager hiển thị mã ghép nối - CHỈ CHO PHÉP MÁY PC XEM!
        if not is_local_request(handler):
            handler.send_response(403)
            handler.send_header("Content-Type", "text/html; charset=utf-8")
            handler.end_headers()
            handler.wfile.write(b"<h1>403 Forbidden: Host Manager is only accessible from local PC desktop.</h1>")
            return True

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

    # 2. AUTHENTICATED ENDPOINTS (Bắt buộc phải có Session Token hợp lệ trong Header)
    elif base_path == "/api/remote/conversations":
        token = extract_session_token(handler) or qs.get("token", [""])[0]
        if not pairing_manager.validate_session(token):
            handler.respond_json({
                "success": False,
                "error": "Unauthorized: Yêu cầu session_token hợp lệ để xem danh sách cuộc trò chuyện!"
            }, status=401)
            return True

        tree = get_synced_antigravity_tree()
        handler.respond_json({
            "success": True,
            "data": tree
        })
        return True

    elif base_path == "/api/remote/conversation/history":
        token = extract_session_token(handler) or qs.get("token", [""])[0]
        if not pairing_manager.validate_session(token):
            handler.respond_json({
                "success": False,
                "error": "Unauthorized: Yêu cầu session_token hợp lệ để đọc lịch sử hội thoại!"
            }, status=401)
            return True

        cid = qs.get("id", [""])[0]
        if not is_valid_conversation_id(cid):
            handler.respond_json({
                "success": False,
                "error": "Invalid conversation_id: Format must match ^[A-Za-z0-9_-]{1,128}$"
            }, status=400)
            return True

        hist = get_conversation_history(cid, limit=20)
        handler.respond_json({
            "success": True,
            "conversation_id": cid,
            "messages": hist
        })
        return True

    elif base_path == "/api/remote/commands/logs":
        # Chỉ máy PC hoặc thiết bị đã xác thực mới xem được nhật ký lệnh
        token = extract_session_token(handler)
        if not is_local_request(handler) and not pairing_manager.validate_session(token):
            handler.respond_json({"success": False, "error": "Unauthorized"}, status=401)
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

    # 3. PUBLIC ASSETS & MOBILE PWA APP
    elif base_path in ["/download/apk", "/download/Antigravity_Remote.apk"]:
        apk_path = os.path.join(ANDROID_DIR, "Antigravity_Remote.apk")
        if os.path.exists(apk_path):
            handler.send_response(200)
            handler.send_header("Content-Type", "application/vnd.android.package-archive")
            handler.send_header("Content-Disposition", 'attachment; filename="Antigravity_Remote.apk"')
            handler.end_headers()
            with open(apk_path, "rb") as f:
                handler.wfile.write(f.read())
            return True

    elif base_path in ["/remote", "/app", "/mobile"]:
        app_html = os.path.join(WEB_DIR, "mobile_app.html")
        if not os.path.exists(app_html):
            app_html = os.path.join(os.path.dirname(__file__), "mobile_app.html")
        if os.path.exists(app_html):
            handler.send_response(200)
            handler.send_header("Content-Type", "text/html; charset=utf-8")
            handler.end_headers()
            with open(app_html, "rb") as f:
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

    return False

def handle_remote_post(handler, path, body):
    """Xử lý các request POST cho Remote Host"""
    # 1. PUBLIC PAIRING HANDSHAKE (Per-IP Rate Limited & Secrets secured)
    if path == "/api/remote/pairing/request-code":
        ip = get_client_ip(handler)
        if not check_ip_rate_limit(ip):
            handler.respond_json({
                "success": False,
                "error": "Too Many Requests: Rate limit exceeded (10 requests/minute per IP). Please try again later."
            }, status=429)
            return True

        email = body.get("email", "")
        dev_name = body.get("device_name", "")
        id_token = body.get("id_token", "")
        res = pairing_manager.request_pairing_from_mobile(email, dev_name, id_token)
        status_code = 200 if res.get("success") else 400
        handler.respond_json(res, status=status_code)
        return True

    elif path == "/api/remote/pairing/verify":
        ip = get_client_ip(handler)
        if not check_ip_rate_limit(ip):
            handler.respond_json({
                "success": False,
                "error": "Too Many Requests: Rate limit exceeded (10 requests/minute per IP). Please try again later."
            }, status=429)
            return True

        email = body.get("email", "")
        code = body.get("code", "")
        dev_name = body.get("device_name", "")
        res = pairing_manager.verify_and_pair_from_mobile(email, code, dev_name)
        status_code = 200 if res.get("success") else 400
        handler.respond_json(res, status=status_code)
        return True

    # 2. DISPATCH COMMAND (Cần Session Token trong Header hoặc Body)
    elif path == "/api/remote/agent/command":
        token = extract_session_token(handler) or body.get("session_token", "")
        cid = body.get("conversation_id", "")
        prompt = body.get("prompt", "")
        image_base64 = body.get("image_base64", "")
        image_name = body.get("image_name", "image.png")

        dev = pairing_manager.validate_session(token)
        if not dev:
            handler.respond_json({
                "success": False,
                "error": "Thiết bị chưa được ghép nối hoặc phiên đã hết hạn. Vui lòng kết nối lại!"
            }, status=401)
            return True

        if not is_valid_conversation_id(cid):
            handler.respond_json({
                "success": False,
                "error": "Invalid conversation_id: Format must match ^[A-Za-z0-9_-]{1,128}$"
            }, status=400)
            return True

        if not prompt and not image_base64:
            handler.respond_json({"success": False, "error": "Thiếu nội dung chỉ thị của lệnh"}, status=400)
            return True

        res = dispatch_command_to_agent(cid, prompt, dev.get("email", ""), image_base64=image_base64, image_name=image_name)
        handler.respond_json(res)
        return True

    # 3. REVOKE DEVICE
    elif path in ["/api/remote/pc/revoke", "/api/remote/device/revoke"]:
        # Nếu hủy từ PC localhost theo email:
        if is_local_request(handler):
            email = body.get("email", "")
            if not is_valid_email(email):
                handler.respond_json({"success": False, "error": "Email không đúng định dạng hợp lệ!"}, status=400)
                return True
            ok = pairing_manager.revoke_device_by_email(email)
            handler.respond_json({"success": ok, "message": f"Đã hủy quyền thiết bị {email}"})
            return True

        # Nếu hủy từ thiết bị di động từ xa: chỉ được hủy CHÍNH token của thiết bị đó
        token = extract_session_token(handler) or body.get("session_token", "")
        if not token:
            handler.respond_json({"success": False, "error": "Unauthorized: Yêu cầu token thiết bị"}, status=401)
            return True

        ok = pairing_manager.revoke_device(token)
        handler.respond_json({"success": ok, "message": "Đã ngắt kết nối thiết bị"})
        return True

    return False
