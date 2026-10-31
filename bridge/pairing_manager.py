import os
import sys
import json
import time
import secrets

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEVICES_FILE = os.path.join(DATA_DIR, "remote_paired_devices.json")
PENDING_FILE = os.path.join(DATA_DIR, "remote_pending_requests.json")

os.makedirs(DATA_DIR, exist_ok=True)

CODE_EXPIRY_SECONDS = 300  # 5 minutes
MAX_FAILED_ATTEMPTS = 5
TOKEN_EXPIRY_SECONDS = 86400 * 7  # 7 days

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
        BƯỚC 1: Điện thoại gửi email lên PC.
        Server sinh mã 6 số cryptographically secure bằng secrets.randbelow(1000000).
        Hết hạn sau 5 phút. Khóa nếu sai quá 5 lần.
        """
        email = str(email).strip().lower()
        if not email or "@" not in email:
            return {"success": False, "error": "Email không hợp lệ!"}

        # Cryptographically secure 6-digit code
        pairing_code = f"{secrets.randbelow(1000000):06d}"
        now = time.time()

        self.pending_requests[email] = {
            "email": email,
            "device_name": device_name or "Mobile Device",
            "pairing_code": pairing_code,
            "requested_at": now,
            "expires_at": now + CODE_EXPIRY_SECONDS,
            "failed_attempts": 0,
            "locked": False,
            "time_str": time.strftime("%H:%M:%S %d/%m/%Y", time.localtime(now)),
            "status": "pending_approval"
        }
        self.save_pending_requests()

        return {
            "success": True,
            "message": "Yêu cầu ghép nối đã được gửi. Vui lòng xem mã code 6 số đang hiển thị trên màn hình PC của bạn để nhập vào (mã có hiệu lực trong 5 phút)."
        }

    def get_pc_pending_codes(self):
        """
        Dành riêng cho màn hình PC nội bộ:
        Chỉ trả về các yêu cầu còn hạn (<= 5 phút) và không bị khóa.
        Tuyệt đối KHÔNG trả session_token ra ngoài!
        """
        self.load_pending_requests()
        now = time.time()
        active_requests = {}
        for em, req in list(self.pending_requests.items()):
            if now < req.get("expires_at", req.get("requested_at", 0) + CODE_EXPIRY_SECONDS):
                active_requests[em] = {
                    "email": req.get("email"),
                    "device_name": req.get("device_name"),
                    "pairing_code": req.get("pairing_code"),
                    "time_str": req.get("time_str"),
                    "expires_in_sec": max(0, int(req.get("expires_at", 0) - now)),
                    "locked": req.get("locked", False)
                }
        self.pending_requests = {em: req for em, req in self.pending_requests.items() if now < req.get("expires_at", 0) + 60}
        self.save_pending_requests()
        return list(active_requests.values())

    def get_connected_devices_public(self):
        """
        Trả về danh sách thiết bị đã kết nối cho PC UI:
        ẨN HOÀN TOÀN session_token để tránh rò rỉ bảo mật!
        """
        self.load_devices()
        now = time.time()
        safe_list = []
        for token, d in self.devices.items():
            # Kiểm tra token còn hạn
            if now - d.get("last_active", 0) > TOKEN_EXPIRY_SECONDS:
                continue
            safe_list.append({
                "device_id": secrets.token_hex(4),
                "email": d.get("email"),
                "device_name": d.get("device_name"),
                "paired_time_str": d.get("paired_time_str"),
                "last_active": d.get("last_active"),
                "role": d.get("role", "admin")
            })
        return safe_list

    def verify_and_pair_from_mobile(self, email: str, input_code: str, device_name: str):
        """
        BƯỚC 2: Điện thoại nhập mã 6 số.
        Kiểm tra hạn 5 phút, giới hạn 5 lần thử sai chống brute-force.
        """
        email = str(email).strip().lower()
        input_code = str(input_code).strip()
        self.load_pending_requests()

        req = self.pending_requests.get(email)
        if not req:
            return {
                "success": False,
                "error": "Không tìm thấy yêu cầu ghép nối hoặc mã đã hết hạn. Vui lòng gửi yêu cầu mới!"
            }

        now = time.time()
        # Kiểm tra hết hạn (5 phút)
        if now > req.get("expires_at", req.get("requested_at", 0) + CODE_EXPIRY_SECONDS):
            del self.pending_requests[email]
            self.save_pending_requests()
            return {
                "success": False,
                "error": "Mã ghép nối đã hết hạn sau 5 phút. Vui lòng gửi yêu cầu mới trên PC!"
            }

        # Kiểm tra số lần nhập sai (Rate Limit 5 lần)
        if req.get("locked", False) or req.get("failed_attempts", 0) >= MAX_FAILED_ATTEMPTS:
            del self.pending_requests[email]
            self.save_pending_requests()
            return {
                "success": False,
                "error": "Đã nhập sai quá 5 lần. Yêu cầu này đã bị khóa vì lý do an toàn! Vui lòng gửi lại yêu cầu mới."
            }

        # So khớp mã an toàn chống timing attack
        actual_code = str(req.get("pairing_code", ""))
        if not secrets.compare_digest(actual_code, input_code):
            req["failed_attempts"] = req.get("failed_attempts", 0) + 1
            if req["failed_attempts"] >= MAX_FAILED_ATTEMPTS:
                del self.pending_requests[email]
                self.save_pending_requests()
                return {
                    "success": False,
                    "error": "Đã nhập sai 5 lần. Mã ghép nối đã bị hủy ngay lập tức vì lý do bảo mật! Vui lòng tạo yêu cầu mới trên PC."
                }
            remaining = MAX_FAILED_ATTEMPTS - req["failed_attempts"]
            self.save_pending_requests()
            return {
                "success": False,
                "error": f"Mã ghép nối không chính xác! Còn {remaining} lần thử trước khi bị khóa."
            }

        # Ghép nối thành công! Tạo session_token cryptographically secure
        session_token = secrets.token_hex(32)
        device_record = {
            "email": email,
            "device_name": device_name or req.get("device_name", "Android Phone"),
            "paired_at": now,
            "paired_time_str": time.strftime("%H:%M:%S %d/%m/%Y", time.localtime(now)),
            "last_active": now,
            "role": "admin",
            "session_token": session_token
        }

        self.devices[session_token] = device_record
        self.save_devices()

        # Xóa khỏi danh sách chờ ngay khi đã dùng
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
            "message": "Ghép nối thành công! Bạn có thể bắt đầu điều khiển Agent."
        }

    def validate_session(self, session_token: str):
        """Kiểm tra session token hợp lệ và còn hạn (7 ngày)"""
        if not session_token or session_token not in self.devices:
            return None
        dev = self.devices[session_token]
        now = time.time()
        # Kiểm tra token hết hạn
        if now - dev.get("last_active", dev.get("paired_at", 0)) > TOKEN_EXPIRY_SECONDS:
            del self.devices[session_token]
            self.save_devices()
            return None
        dev["last_active"] = now
        self.save_devices()
        return dev

    def revoke_device_by_email(self, email: str):
        """Hủy quyền thiết bị theo email (chỉ cho PC Host)"""
        email = email.strip().lower()
        to_del = [tok for tok, d in self.devices.items() if d.get("email", "").lower() == email]
        for tok in to_del:
            del self.devices[tok]
        if to_del:
            self.save_devices()
            return True
        return False

    def revoke_device(self, session_token: str):
        """Hủy quyền thiết bị bằng session_token"""
        if session_token in self.devices:
            del self.devices[session_token]
            self.save_devices()
            return True
        return False

pairing_manager = PairingManager()
