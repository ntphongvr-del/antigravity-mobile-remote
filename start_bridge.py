import os
import sys

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import json
import time
import subprocess
import threading
import webbrowser
from urllib.parse import urlparse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

# Setup directory paths
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    CURR_DIR = sys._MEIPASS
else:
    CURR_DIR = os.path.dirname(os.path.abspath(__file__))
if CURR_DIR not in sys.path:
    sys.path.insert(0, CURR_DIR)

from bridge.remote_routes import handle_remote_get, handle_remote_post, set_tunnel_url

PORT = int(os.environ.get("AMR_PORT", "5678"))
# Mặc định chỉ lắng nghe 127.0.0.1 (cloudflared kết nối qua 127.0.0.1). Dùng --lan hoặc AMR_LAN=1 để mở ra Wi-Fi.
LAN_MODE = ("--lan" in sys.argv) or os.environ.get("AMR_LAN", "").strip() in ("1", "true", "yes")
BIND_HOST = "0.0.0.0" if LAN_MODE else "127.0.0.1"
NO_TUNNEL = "--no-tunnel" in sys.argv

MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB (đủ cho ảnh base64)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class BridgeRequestHandler(BaseHTTPRequestHandler):
    def end_headers(self):
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        super().end_headers()

    def respond_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self):
        # Không bật CORS: UI được phục vụ cùng origin bởi chính bridge.
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if self.path == "/" or self.path == "":
            self.send_response(302)
            self.send_header("Location", "/remote")
            self.end_headers()
            return
        if handle_remote_get(self, self.path):
            return
        self.send_error(404, "Not Found")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            content_len = int(self.headers.get("Content-Length", 0))
        except ValueError:
            content_len = -1
        if content_len < 0 or content_len > MAX_BODY_BYTES:
            self.close_connection = True
            self.respond_json({"success": False, "error": "Request body quá lớn (tối đa 10 MB)"}, status=413)
            return
        body_bytes = self.rfile.read(content_len) if content_len > 0 else b"{}"
        try:
            body = json.loads(body_bytes.decode("utf-8"))
            if not isinstance(body, dict):
                body = {}
        except Exception:
            body = {}
        try:
            if handle_remote_post(self, path, body):
                return
            self.respond_json({"success": False, "error": f"Endpoint not found: {path}"}, status=404)
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                self.respond_json({"success": False, "error": f"Internal server error: {e}"}, status=500)
            except Exception:
                pass

    def log_message(self, format, *args):
        # Silence static request logging
        pass

def run_tunnel():
    from bridge.app_platform import ensure_cloudflared, get_app_dir
    cf_bin = os.path.join(CURR_DIR, "cloudflared.exe")
    if not os.path.exists(cf_bin):
        import shutil
        which_cf = shutil.which("cloudflared")
        if which_cf:
            cf_bin = which_cf
        else:
            app_bin = os.path.join(get_app_dir(), "cloudflared.exe" if os.name == "nt" else "cloudflared")
            if os.path.exists(app_bin):
                cf_bin = app_bin
            else:
                try:
                    print("[*] Đang tự động tải và xác thực cloudflared...")
                    cf_bin = ensure_cloudflared()
                except Exception as e:
                    print(f"[*] Không thể tự động tải cloudflared: {e}")

    if not os.path.exists(cf_bin):
        print("\n[INFO] Không tìm thấy cloudflared.exe.")
        if BIND_HOST == "0.0.0.0":
            print(f"👉 Bạn có thể truy cập qua mạng nội bộ Wifi: http://<IP_PC>:{PORT}/remote\n")
        else:
            print("👉 Muốn dùng qua Wi-Fi nội bộ, chạy lại với: python start_bridge.py --lan\n")
        return

    cmd = [cf_bin, "tunnel", "--url", f"http://127.0.0.1:{PORT}"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    print("\n[Đang khởi tạo đường truyền bảo mật HTTPS từ Cloudflare...]")
    tunnel_url = None
    for line in proc.stdout:
        if "trycloudflare.com" in line:
            import re
            m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
            if m:
                tunnel_url = m.group(0)
                break

    if tunnel_url:
        set_tunnel_url(tunnel_url)
        remote_url = f"{tunnel_url.rstrip('/')}/remote"

        print("\n" + "=" * 72)
        print("🎉 ANTIGRAVITY MOBILE BRIDGE READY!")
        print("=" * 72)
        print("📱 CLOUD TUNNEL URL (FOR MOBILE APP / BROWSER):")
        print(f"   {tunnel_url}")
        print(f"   Direct WebApp: {remote_url}")
        print("=" * 72)

        # Print Terminal QR Code
        try:
            import qrcode, io
            qr = qrcode.QRCode(border=1)
            qr.add_data(remote_url)
            f = io.StringIO()
            qr.print_ascii(out=f, invert=True)
            print("\n📷 SCAN THIS QR CODE WITH YOUR PHONE CAMERA TO CONNECT INSTANTLY:")
            print(f.getvalue())
        except Exception:
            pass

        print("👉 QUICK PAIRING INSTRUCTIONS:")
        print("   1. Open Camera / Lens on your phone and scan the QR code above.")
        print("   2. Or copy the link into Antigravity Remote Android App (.apk).")
        print("   3. Tap 'Connect & Sync' to pair PC and Phone immediately.")
        print("=" * 72 + "\n")
        try:
            webbrowser.open(f"http://localhost:{PORT}/host")
        except Exception:
            pass

def main():
    print("=" * 72)
    print("🚀 KHỞI ĐỘNG CỔNG KẾT NỐI ANTIGRAVITY MOBILE BRIDGE")
    print(f"[*] Đang lắng nghe cục bộ tại cổng {PORT}...")
    print("=" * 72)

    from bridge.app_platform import is_antigravity_ide_running
    if not is_antigravity_ide_running():
        print("[!] Antigravity not detected, open Antigravity IDE first.")

    if LAN_MODE:
        print("[!] CẢNH BÁO: --lan đang bật, bridge lắng nghe trên 0.0.0.0. Mọi máy trong cùng mạng Wi-Fi")
        print("    đều truy cập được trang ghép nối (HTTP không mã hoá). Chỉ dùng trên mạng tin cậy.")

    custom_tunnel = os.environ.get("AMR_TUNNEL_URL", "").strip()
    if custom_tunnel:
        set_tunnel_url(custom_tunnel)
        print(f"[*] Sử dụng custom tunnel URL: {custom_tunnel}")
    elif not NO_TUNNEL:
        t = threading.Thread(target=run_tunnel, daemon=True)
        t.start()

    server = ThreadingHTTPServer((BIND_HOST, PORT), BridgeRequestHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[!] Đã dừng máy chủ kết nối.")

if __name__ == "__main__":
    main()
