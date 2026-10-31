import os
import json
import time
import hmac
import hashlib
import re
import secrets
import threading

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")

def is_valid_email(email: str) -> bool:
    if not email or not isinstance(email, str):
        return False
    email = email.strip()
    return len(email) <= 254 and bool(EMAIL_REGEX.match(email))

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("AMR_DATA_DIR") or os.path.join(BASE_DIR, "data")
DEVICES_FILE = os.path.join(DATA_DIR, "remote_paired_devices.json")
PENDING_FILE = os.path.join(DATA_DIR, "remote_pending_requests.json")

os.makedirs(DATA_DIR, exist_ok=True)

CODE_TTL_SECONDS = 5 * 60          # Mã ghép nối hết hạn sau 5 phút
MAX_FAILED_ATTEMPTS = 5            # Sai 5 lần -> huỷ mã
SESSION_TTL_SECONDS = 30 * 24 * 3600  # Phiên hết hạn sau 30 ngày không hoạt động


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def device_id_from_hash(token_hash: str) -> str:
    """ID công khai của thiết bị (không thể suy ra token)."""
    return hashlib.sha256(("devid:" + token_hash).encode("utf-8")).hexdigest()[:16]


def _new_code() -> str:
    return f"{secrets.randbelow(1000000):06d}"


class PairingManager:
    """
    devices: { sha256(session_token): record }  -- KHÔNG lưu token gốc.
    """

    def __init__(self):
        self.lock = threading.RLock()
        self.load_devices()
        self.load_pending_requests()

    # ---------- persistence ----------
    def load_devices(self):
        self.devices = {}
        if os.path.exists(DEVICES_FILE):
            try:
                with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                migrated = False
                for key, rec in raw.items():
                    if not isinstance(rec, dict):
                        migrated = True
                        continue
                    if "session_token" in rec or "token_hash" not in rec:
                        # Định dạng cũ lưu token gốc -> chuyển sang hash, xoá token gốc.
                        tok = rec.pop("session_token", None) or key
                        th = hash_token(tok)
                        rec["token_hash"] = th
                        rec["device_id"] = device_id_from_hash(th)
                        rec.setdefault("last_active", time.time())
                        self.devices[th] = rec
                        migrated = True
                    else:
                        self.devices[rec["token_hash"]] = rec
                if migrated:
                    self.save_devices()
                return
            except Exception:
                pass
        self.save_devices()

    def save_devices(self):
        with self.lock:
            tmp = DEVICES_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.devices, f, indent=2, ensure_ascii=False)
            os.replace(tmp, DEVICES_FILE)

    def load_pending_requests(self):
        # Mã ghép nối chỉ giữ trong RAM; xoá file cũ (có thể chứa mã dạng rõ) nếu còn.
        self.pending_requests = {}
        try:
            if os.path.exists(PENDING_FILE):
                os.remove(PENDING_FILE)
        except Exception:
            pass

    def _purge_expired(self):
        now = time.time()
        for em, req in list(self.pending_requests.items()):
            if now - req.get("requested_at", 0) > CODE_TTL_SECONDS:
                del self.pending_requests[em]

    # ---------- pairing ----------
    def request_pairing_from_mobile(self, email: str, device_name: str, id_token: str = ""):
        email = str(email).strip().lower()[:254]
        if not is_valid_email(email):
            return {"success": False, "error": "Email không hợp lệ!"}
        device_name = str(device_name or "Android Device")[:80]
        with self.lock:
            self._purge_expired()
            code = _new_code()
            self.pending_requests[email] = {
                "email": email,
                "device_name": device_name,
                "pairing_code": code,
                "requested_at": time.time(),
                "time_str": time.strftime("%H:%M:%S %d/%m/%Y"),
                "failed_attempts": 0,
                "status": "pending_approval",
            }
        print("\n" + "=" * 60)
        print("[!] [YEU CAU GHEP NOI MOI TU DIEN THOAI]")
        print(f"[*] Thiet bi : {device_name}")
        print(f"[*] Email    : {email}")
        print(f"[*] MA CODE 6 CHU SO: {code}")
        print("[*] Het han sau 5 phut.")
        print("=" * 60 + "\n", flush=True)
        return {
            "success": True,
            "message": "Yêu cầu đã được gửi tới PC. Vui lòng xem mã code hiển thị trên màn hình PC của bạn để nhập vào (hết hạn sau 5 phút)."
        }

    def get_pc_pending_codes(self):
        """Chỉ dành cho màn hình PC (local-only)."""
        with self.lock:
            self._purge_expired()
            out = []
            for req in self.pending_requests.values():
                r = {k: v for k, v in req.items() if k != "failed_attempts"}
                r["expires_in"] = max(0, int(CODE_TTL_SECONDS - (time.time() - req["requested_at"])))
                out.append(r)
            return out

    def approve_from_pc(self, email: str):
        email = str(email).lower()
        with self.lock:
            if email in self.pending_requests:
                self.pending_requests[email]["status"] = "approved_by_pc"
                return True
        return False

    def verify_and_pair_from_mobile(self, email: str, input_code: str, device_name: str):
        email = str(email).strip().lower()
        input_code = str(input_code).strip()
        with self.lock:
            self._purge_expired()
            req = self.pending_requests.get(email)
            if not req:
                return {"success": False,
                        "error": "Không có yêu cầu ghép nối hợp lệ cho email này (hoặc mã đã hết hạn / bị huỷ). Vui lòng gửi yêu cầu mới!"}
            if not hmac.compare_digest(req["pairing_code"].encode(), input_code.encode()):
                req["failed_attempts"] += 1
                if req["failed_attempts"] >= MAX_FAILED_ATTEMPTS:
                    del self.pending_requests[email]
                    return {"success": False, "error": "Sai quá nhiều lần. Mã đã bị huỷ, vui lòng gửi yêu cầu mới."}
                return {"success": False, "error": "Mã ghép nối không chính xác!"}

            session_token = secrets.token_hex(32)
            th = hash_token(session_token)
            now = time.time()
            self.devices[th] = {
                "email": email,
                "device_name": str(device_name or req.get("device_name", "Android Phone"))[:80],
                "paired_at": now,
                "paired_time_str": time.strftime("%H:%M:%S %d/%m/%Y"),
                "last_active": now,
                "role": "admin",
                "token_hash": th,
                "device_id": device_id_from_hash(th),
            }
            del self.pending_requests[email]
            self.save_devices()

        return {
            "success": True,
            "session_token": session_token,  # chỉ trả về đúng 1 lần cho thiết bị vừa ghép nối
            "role": "admin",
            "user": {"email": email, "name": email.split("@")[0].upper()},
            "message": "Ghép nối thành công! Bạn có thể bắt đầu ra lệnh cho các con Agent."
        }

    # ---------- sessions ----------
    def validate_session(self, session_token: str):
        if not session_token or not isinstance(session_token, str):
            return None
        th = hash_token(session_token)
        with self.lock:
            dev = self.devices.get(th)
            if not dev:
                return None
            now = time.time()
            if now - dev.get("last_active", 0) > SESSION_TTL_SECONDS:
                del self.devices[th]
                self.save_devices()
                return None
            # Ghi file tối đa mỗi 10 phút để tránh I/O thừa
            if now - dev.get("last_active", 0) > 600:
                dev["last_active"] = now
                self.save_devices()
            else:
                dev["last_active"] = now
            return dev

    def list_devices_public(self):
        """Danh sách thiết bị KHÔNG chứa token / hash."""
        with self.lock:
            return [{
                "device_id": d.get("device_id"),
                "email": d.get("email"),
                "device_name": d.get("device_name"),
                "paired_time_str": d.get("paired_time_str"),
                "last_active": d.get("last_active"),
                "role": d.get("role"),
            } for d in self.devices.values()]

    def revoke_device(self, device_id: str = "", email: str = ""):
        with self.lock:
            victims = [k for k, d in self.devices.items()
                       if (device_id and d.get("device_id") == device_id)
                       or (email and not device_id and d.get("email") == str(email).lower())]
            for k in victims:
                del self.devices[k]
            if victims:
                self.save_devices()
            return bool(victims)


pairing_manager = PairingManager()
