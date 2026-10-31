import os
import sys
import json
import time
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(BASE_DIR, "web")
ANDROID_DIR = os.path.join(BASE_DIR, "android")
sys.path.insert(0, BASE_DIR)

from bridge.pairing_manager import pairing_manager
from bridge.antigravity_sync import get_synced_antigravity_tree, get_conversation_history, dispatch_command_to_agent

CURRENT_TUNNEL_STATE = {
    "tunnel_url": "",
    "remote_url": ""
}

def set_tunnel_url(url: str):
    CURRENT_TUNNEL_STATE["tunnel_url"] = url
    CURRENT_TUNNEL_STATE["remote_url"] = f"{url.rstrip('/')}/remote"

def handle_remote_get(handler, path):
    """Xử lý các request GET cho Remote Host"""
    parsed = urlparse(path)
    base_path = parsed.path
    qs = parse_qs(parsed.query)

    if base_path in ["/api/remote/tunnel/info", "/api/remote/tunnel"]:
        handler.respond_json({
            "success": True,
            "tunnel_url": CURRENT_TUNNEL_STATE["tunnel_url"],
            "remote_url": CURRENT_TUNNEL_STATE["remote_url"]
        })
        return True

    elif base_path in ["/api/remote/pc/pending-requests", "/api/remote/pairing/pending"]:
        # Endpoint dành cho PC: Xem mã code của các email đang yêu cầu
        requests_list = pairing_manager.get_pc_pending_codes()
        connected = list(pairing_manager.devices.values())
        handler.respond_json({
            "success": True,
            "pending_requests": requests_list,
            "connected_devices": connected,
            "paired_devices": connected
        })
        return True

    elif base_path == "/api/remote/conversations":
        # Đồng bộ danh sách thư mục & Agent từ Antigravity PC
        tree = get_synced_antigravity_tree()
        handler.respond_json({
            "success": True,
            "data": tree
        })
        return True

    elif base_path == "/api/remote/conversation/history":
        cid = qs.get("id", [""])[0]
        if not cid:
            handler.respond_json({"success": False, "error": "Thiếu conversation_id"})
            return True
        hist = get_conversation_history(cid, limit=20)
        handler.respond_json({
            "success": True,
            "conversation_id": cid,
            "messages": hist
        })
        return True

    elif base_path == "/api/remote/commands/logs":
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
        apk_path = os.path.join(ANDROID_DIR, "Antigravity_Remote.apk")
        if not os.path.exists(apk_path):
            apk_path = os.path.join(BASE_DIR, "Antigravity_Remote.apk")
        if os.path.exists(apk_path):
            handler.send_response(200)
            handler.send_header("Content-Type", "application/vnd.android.package-archive")
            handler.send_header("Content-Disposition", 'attachment; filename="Antigravity_Remote.apk"')
            handler.send_header("Content-Length", str(os.path.getsize(apk_path)))
            handler.end_headers()
            with open(apk_path, "rb") as f:
                handler.wfile.write(f.read())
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
    """Xử lý các request POST cho Remote Host"""
    if path == "/api/remote/pairing/request-code":
        # BƯỚC 1: Điện thoại gửi email lên PC
        email = body.get("email", "")
        dev_name = body.get("device_name", "")
        id_token = body.get("id_token", "")
        res = pairing_manager.request_pairing_from_mobile(email, dev_name, id_token)
        handler.respond_json(res)
        return True

    elif path == "/api/remote/pairing/verify":
        # BƯỚC 2: Điện thoại gửi mã code nhìn thấy trên PC
        email = body.get("email", "")
        code = body.get("code", "")
        dev_name = body.get("device_name", "")
        res = pairing_manager.verify_and_pair_from_mobile(email, code, dev_name)
        handler.respond_json(res)
        return True

    elif path == "/api/remote/agent/command":
        # Ra lệnh trực tiếp cho một con Agent cụ thể
        token = body.get("session_token", "")
        cid = body.get("conversation_id", "")
        prompt = body.get("prompt", "")
        image_base64 = body.get("image_base64", "")
        image_name = body.get("image_name", "image.png")

        dev = pairing_manager.validate_session(token)
        if not dev:
            handler.respond_json({
                "success": False,
                "error": "Thiết bị chưa được ghép nối hoặc phiên đã hết hạn. Vui lòng kết nối lại!"
            })
            return True

        if not cid or (not prompt and not image_base64):
            handler.respond_json({"success": False, "error": "Thiếu conversation_id hoặc nội dung lệnh"})
            return True

        res = dispatch_command_to_agent(cid, prompt, dev.get("email", ""), image_base64=image_base64, image_name=image_name)
        handler.respond_json(res)
        return True

    elif path == "/api/remote/pc/revoke":
        token = body.get("session_token", "")
        ok = pairing_manager.revoke_device(token)
        handler.respond_json({"success": ok, "message": "Đã ngắt kết nối thiết bị"})
        return True

    return False
