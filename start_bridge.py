import os
import sys
import json
import time
import subprocess
import threading
import webbrowser
from urllib.parse import urlparse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

# Setup directory paths
CURR_DIR = os.path.dirname(os.path.abspath(__file__))
if CURR_DIR not in sys.path:
    sys.path.insert(0, CURR_DIR)

from bridge.remote_routes import handle_remote_get, handle_remote_post, set_tunnel_url

PORT = 5678

class BridgeRequestHandler(BaseHTTPRequestHandler):
    def _apply_cors_headers(self):
        origin = self.headers.get("Origin", "")
        if not origin:
            return
        # Security hardening: reject wildcard CORS. Only allow loopback, cloudflare tunnel, or native WebView
        allowed = False
        if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
            allowed = True
        elif origin.endswith(".trycloudflare.com"):
            allowed = True
        elif origin == "null":
            allowed = True

        if allowed:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Session-Token, Authorization")
            self.send_header("Vary", "Origin")

    def respond_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._apply_cors_headers()
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(200)
        self._apply_cors_headers()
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
        MAX_BODY_SIZE = 10 * 1024 * 1024  # 10 MB
        try:
            content_len = int(self.headers.get("Content-Length", 0))
        except (ValueError, TypeError):
            content_len = 0

        if content_len > MAX_BODY_SIZE:
            self.respond_json({
                "success": False,
                "error": "Payload Too Large: Request body exceeds 10 MB limit."
            }, status=413)
            return

        body_bytes = self.rfile.read(content_len) if content_len > 0 else b"{}"
        try:
            body = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            body = {}
        if handle_remote_post(self, path, body):
            return
        self.respond_json({"success": False, "error": f"Endpoint not found: {path}"}, status=404)

    def log_message(self, format, *args):
        # Silence static request logging
        pass

def run_tunnel():
    cf_bin = os.path.join(CURR_DIR, "cloudflared.exe")
    if not os.path.exists(cf_bin):
        import shutil
        which_cf = shutil.which("cloudflared")
        if which_cf:
            cf_bin = which_cf

    if not os.path.exists(cf_bin):
        print("\n[INFO] Không tìm thấy cloudflared.exe.")
        print(f"👉 Bạn có thể truy cập qua mạng nội bộ Wifi: http://<IP_PC>:{PORT}/remote\n")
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

    t = threading.Thread(target=run_tunnel, daemon=True)
    t.start()

    host = os.environ.get("BRIDGE_HOST", "127.0.0.1")
    server = ThreadingHTTPServer((host, PORT), BridgeRequestHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[!] Đã dừng máy chủ kết nối.")

if __name__ == "__main__":
    main()
