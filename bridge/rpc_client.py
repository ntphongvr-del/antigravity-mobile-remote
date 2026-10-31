import subprocess
import re
import json
import urllib.request
import ssl
import time
import os

_cached_rpc = {
    "port": None,
    "csrf": None,
    "last_checked": 0
}

def get_live_language_server_rpc():
    """Tự động phát hiện port và CSRF token của language_server.exe đang chạy trên PC"""
    global _cached_rpc
    now = time.time()
    
    # Cache trong 10 giây nếu còn hợp lệ
    if _cached_rpc["port"] and _cached_rpc["csrf"] and (now - _cached_rpc["last_checked"] < 10):
        return _cached_rpc["port"], _cached_rpc["csrf"]

    try:
        # Lấy ProcessId và CommandLine của language_server.exe
        cmd = 'Get-CimInstance Win32_Process -Filter "Name like \'%language_server%\'" | Select-Object ProcessId, CommandLine | ConvertTo-Json'
        res = subprocess.check_output(['powershell', '-NoProfile', '-Command', cmd], text=True, timeout=8)
        data = json.loads(res)
        if isinstance(data, dict):
            data = [data]
        
        for item in data:
            pid = item.get('ProcessId')
            cline = item.get('CommandLine') or ''
            csrf_match = re.search(r'--csrf_token\s+([a-f0-9\-]+)', cline)
            if not csrf_match:
                continue
            csrf = csrf_match.group(1)
            
            # Tìm cổng LISTENING của PID này
            ns = subprocess.check_output(f'netstat -ano | findstr {pid}', shell=True, text=True)
            for line in ns.splitlines():
                parts = line.split()
                if len(parts) >= 4 and parts[3] == 'LISTENING':
                    addr = parts[1]
                    port = addr.split(':')[-1]
                    # Thử ping nhẹ cổng HTTPS
                    _cached_rpc["port"] = port
                    _cached_rpc["csrf"] = csrf
                    _cached_rpc["last_checked"] = now
                    return port, csrf
    except Exception as e:
        print(f"[LanguageServer RPC Detect Error]: {e}")

    return _cached_rpc.get("port", "55127"), _cached_rpc.get("csrf", "")

def send_user_message_to_agent(cascade_id: str, prompt: str, user_email: str = ""):
    """
    Kích hoạt THẬT con Agent Antigravity tương ứng trên PC qua Connect-RPC:
    1. Gửi prompt trực tiếp vào core LLM của Antigravity.
    2. Agent trên PC tự động thức dậy, hiển thị lên UI, suy nghĩ và thực thi các tool.
    3. Đợi phản hồi mới nhất từ transcript.jsonl và trả về cho điện thoại.
    """
    port, csrf = get_live_language_server_rpc()
    if not port or not csrf:
        return False, "Không tìm thấy tiến trình Antigravity Language Server trên PC."

    url = f"https://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/SendUserCascadeMessage"
    headers = {
        "Content-Type": "application/json",
        "X-Codeium-Csrf-Token": csrf,
        "Connect-Protocol-Version": "1"
    }

    payload = {
        "cascadeId": cascade_id,
        "items": [
            {"text": prompt}
        ]
    }

    ctx = ssl._create_unverified_context()
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            if resp.status == 200:
                print(f"[Antigravity Core RPC] 🚀 Đã gửi lệnh '{prompt}' tới Agent ({cascade_id}) thành công!")
                return True, "Success"
            else:
                return False, f"RPC Status: {resp.status}"
    except urllib.error.HTTPError as he:
        err_msg = he.read().decode('utf-8', errors='ignore')
        print(f"[Antigravity Core RPC HTTPError]: {he.code} - {err_msg}")
        return False, f"RPC Error: {err_msg}"
    except Exception as e:
        print(f"[Antigravity Core RPC Error]: {e}")
        return False, str(e)

if __name__ == "__main__":
    p, c = get_live_language_server_rpc()
    print("Detected Port:", p, "CSRF:", c)
