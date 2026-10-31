import os
import sys
import json
import time
import random
import secrets
import urllib.request
import urllib.error

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEVICES_FILE = os.path.join(DATA_DIR, "remote_paired_devices.json")
PENDING_FILE = os.path.join(DATA_DIR, "remote_pending_requests.json")

os.makedirs(DATA_DIR, exist_ok=True)

class PairingManager:
    def __init__(self):
        self.load_devices()
        self.load_pending_requests()

    def load_devices(self):
        if os.path.exists(DEVICES_FILE):
            try:
                with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                    self.devices = json.load(f)
                    return
            except Exception:
                pass
        self.devices = {}
        self.save_devices()

    def save_devices(self):
        with open(DEVICES_FILE, "w", encoding="utf-8") as f:
            json.dump(self.devices, f, indent=2, ensure_ascii=False)

    def load_pending_requests(self):
        if os.path.exists(PENDING_FILE):
            try:
                with open(PENDING_FILE, "r", encoding="utf-8") as f:
                    self.pending_requests = json.load(f)
                    return
            except Exception:
                pass
        self.pending_requests = {}
        self.save_pending_requests()

    def save_pending_requests(self):
        with open(PENDING_FILE, "w", encoding="utf-8") as f:
            json.dump(self.pending_requests, f, indent=2, ensure_ascii=False)

    def request_pairing_from_mobile(self, email: str, device_name: str, id_token: str = ""):
        """
        BƯỚC 1: Điện thoại gửi yêu cầu ghép nối với email đăng nhập trên thiết bị.
        Server PC sẽ ghi nhận và sinh mã 6 số ĐÍCH DANH cho email này.
        CHỈ KHI CÓ EMAIL NÀY THÌ TRÊN PC MỚI HIỂN THỊ MÃ CODE.
        """
        email = str(email).strip().lower()
        if not email or "@" not in email:
            return {"success": False, "error": "Email không hợp lệ!"}

        # Sinh mã 6 số riêng biệt cho email này
        pairing_code = str(random.randint(100000, 999999))
        self.pending_requests[email] = {
            "email": email,
            "device_name": device_name or "Android Device",
            "pairing_code": pairing_code,
            "requested_at": time.time(),
            "time_str": time.strftime("%H:%M:%S %d/%m/%Y"),
            "status": "pending_approval"
        }
        self.save_pending_requests()

        return {
            "success": True,
            "message": f"Yêu cầu đã được gửi tới PC. Vui lòng xem mã code hiển thị trên màn hình PC của bạn để nhập vào."
        }

    def get_pc_pending_codes(self):
        """
        Dành cho màn hình PC: Chỉ hiển thị các email đang gửi yêu cầu và mã code tương ứng
        """
        self.load_pending_requests()
        # Lọc các yêu cầu trong vòng 30 phút
        now = time.time()
        active_requests = {}
        for em, req in list(self.pending_requests.items()):
            if now - req.get("requested_at", 0) < 1800:
                active_requests[em] = req
        self.pending_requests = active_requests
        self.save_pending_requests()
        return list(active_requests.values())

    def approve_from_pc(self, email: str):
        """Chủ máy trên PC bấm duyệt cho email này"""
        email = email.lower()
        if email in self.pending_requests:
            self.pending_requests[email]["status"] = "approved_by_pc"
            self.save_pending_requests()
            return True
        return False

    def verify_and_pair_from_mobile(self, email: str, input_code: str, device_name: str):
        """
        BƯỚC 2: Điện thoại nhập đúng mã 6 số hiển thị trên PC để hoàn tất ghép nối
        """
        email = str(email).strip().lower()
        input_code = str(input_code).strip()
        self.load_pending_requests()

        req = self.pending_requests.get(email)
        if not req:
            return {
                "success": False,
                "error": f"Không tìm thấy yêu cầu ghép nối cho email {email}. Vui lòng gửi yêu cầu trước!"
            }

        # Kiểm tra mã code
        if req.get("pairing_code") != input_code:
            return {
                "success": False,
                "error": "Mã ghép nối không chính xác!"
            }

        # Ghép nối thành công! Tạo session_token
        session_token = secrets.token_hex(32)
        device_record = {
            "email": email,
            "device_name": device_name or req.get("device_name", "Android Phone"),
            "paired_at": time.time(),
            "paired_time_str": time.strftime("%H:%M:%S %d/%m/%Y"),
            "last_active": time.time(),
            "role": "admin",
            "session_token": session_token
        }

        self.devices[session_token] = device_record
        self.save_devices()

        # Xóa khỏi danh sách chờ
        del self.pending_requests[email]
        self.save_pending_requests()

        return {
            "success": True,
            "session_token": session_token,
            "role": device_record["role"],
            "user": {
                "email": email,
                "name": email.split("@")[0].upper()
            },
            "message": "Ghép nối thành công! Bạn có thể bắt đầu ra lệnh cho các con Agent."
        }

    def validate_session(self, session_token: str):
        """Kiểm tra session token hợp lệ"""
        if not session_token or session_token not in self.devices:
            return None
        dev = self.devices[session_token]
        dev["last_active"] = time.time()
        return dev

    def revoke_device(self, session_token: str):
        """Hủy quyền thiết bị"""
        if session_token in self.devices:
            del self.devices[session_token]
            self.save_devices()
            return True
        return False

pairing_manager = PairingManager()
