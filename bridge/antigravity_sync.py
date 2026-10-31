import os
import sys
import json
import sqlite3
import datetime
import subprocess
import requests
import time
import urllib.request
import ssl
import re

USER_PROFILE = os.environ.get("USERPROFILE", os.path.expanduser("~"))
APPDATA_ROAMING = os.environ.get("APPDATA", os.path.join(USER_PROFILE, "AppData", "Roaming"))
APP_DATA_DIR = os.path.join(USER_PROFILE, ".gemini", "antigravity")
ROAMING_DIR = os.path.join(APPDATA_ROAMING, "Antigravity")
DB_PATH = os.path.join(APP_DATA_DIR, "conversation_summaries.db")
STORAGE_FILE = os.path.join(ROAMING_DIR, "app_storage.json")
BRAIN_DIR = os.path.join(APP_DATA_DIR, "brain")

def get_synced_antigravity_tree():
    r"""
    Đồng bộ ĐỘNG toàn bộ danh mục Pinned Conversations và Projects từ PC.
    Tự động quét toàn bộ thư mục thực tế trên PC (D:\Bot) và ánh xạ thông minh,
    không giới hạn và tự động nhận diện 100% khi người dùng thêm/đổi thư mục mới.
    """
    if not os.path.exists(DB_PATH):
        return {"pinned": [], "projects": {}}

    try:
        con = sqlite3.connect(DB_PATH)
        cur = con.cursor()
        rows = cur.execute("""
            SELECT conversation_id, title, workspace_uris, project_id, last_modified_time
            FROM conversation_summaries
            ORDER BY last_modified_time DESC
        """).fetchall()

        fts_map = {}
        try:
            for cid, ws, pr in cur.execute("SELECT conversation_id, workspace, project FROM conversations_fts").fetchall():
                if cid not in fts_map or ws:
                    fts_map[cid] = (ws, pr)
        except Exception:
            pass

        con.close()
    except Exception as e:
        print(f"[Sync Error] DB read error: {e}")
        return {"pinned": [], "projects": {}}

    pinned_ids = []
    if os.path.exists(STORAGE_FILE):
        try:
            with open(STORAGE_FILE, "r", encoding="utf-8") as f:
                storage_data = json.load(f)
                raw_pinned = storage_data.get("pinned_conversations_order", [])
                if isinstance(raw_pinned, str):
                    pinned_ids = json.loads(raw_pinned)
                else:
                    pinned_ids = raw_pinned or []
        except Exception:
            pass

    # Tự động quét các thư mục dự án trên máy để tự động bắt kịp mọi thay đổi
    search_roots = [r"D:\Bot", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
    known_dirs = {}
    for bot_root in search_roots:
        if os.path.exists(bot_root):
            try:
                for d in os.listdir(bot_root):
                    full_d = os.path.join(bot_root, d)
                    if os.path.isdir(full_d):
                        known_dirs[d.lower().replace("_", " ")] = d
                        known_dirs[d.lower()] = d
            except Exception:
                pass

    def detect_folder(title: str, ws_raw: str, cid: str, pid: str) -> str:
        # 1. Match from conversation title to detected directory names (e.g. "Backend API" -> "Backend")
        t_clean = (title or "").lower().replace("_", " ")
        for d_key, d_name in sorted(known_dirs.items(), key=lambda x: -len(x[0])):
            if len(d_key) >= 3 and d_key in t_clean:
                return d_name

        # 2. Parse URI workspace directory (e.g. file:///projects/my_app -> my_app)
        if ws_raw and ws_raw != "[]":
            try:
                import urllib.parse
                uris = json.loads(ws_raw)
                if uris and isinstance(uris, list) and len(uris) > 0:
                    clean_path = urllib.parse.unquote(uris[0]).replace("file:///", "").replace("file://", "").replace("/", "\\")
                    base = os.path.basename(clean_path.rstrip("\\/"))
                    base_key = base.lower().replace("_", " ")
                    if base_key in known_dirs:
                        return known_dirs[base_key]
                    if base.lower() in known_dirs:
                        return known_dirs[base.lower()]
                    if base:
                        return base
            except Exception:
                pass

        # 3. Phân tích từ FTS index
        if cid in fts_map:
            f_ws, f_pr = fts_map[cid]
            if f_ws:
                import urllib.parse
                clean_f = os.path.basename(urllib.parse.unquote(f_ws).rstrip("\\/"))
                if clean_f.lower().replace("_", " ") in known_dirs:
                    return known_dirs[clean_f.lower().replace("_", " ")]
                if clean_f:
                    return clean_f
            if f_pr:
                return f_pr

        # 4. Mặc định
        return "General"

    pinned_list = []
    projects_dict = {}

    for r in rows:
        cid, title, ws, pid, mod_time = r
        if not title:
            continue

        folder_name = detect_folder(title, ws, cid, pid)

        item = {
            "id": cid,
            "title": title,
            "folder": folder_name,
            "project_name": folder_name,
            "last_modified": mod_time
        }

        if cid in pinned_ids:
            pinned_list.append(item)

        if folder_name not in projects_dict:
            projects_dict[folder_name] = []
        projects_dict[folder_name].append(item)

    # Giữ đúng thứ tự Pinned như trên PC
    pinned_sorted = []
    for pid in pinned_ids:
        for p in pinned_list:
            if p["id"] == pid and p not in pinned_sorted:
                pinned_sorted.append(p)

    return {
        "pinned": pinned_sorted if pinned_sorted else pinned_list,
        "projects": projects_dict
    }

def get_conversation_history(convo_id: str, limit: int = 20):
    """Đọc lịch sử hội thoại của con Agent được chọn từ transcript.jsonl"""
    transcript_file = os.path.join(BRAIN_DIR, convo_id, ".system_generated", "logs", "transcript.jsonl")
    if not os.path.exists(transcript_file):
        return []

    messages = []
    try:
        with open(transcript_file, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    m_type = obj.get("type", "")
                    content = obj.get("content", "")
                    if not content or content == "None":
                        continue

                    if m_type == "USER_INPUT":
                        # Làm sạch thẻ USER_REQUEST và thông tin metadata hệ thống
                        clean_text = content.replace("<USER_REQUEST>", "").replace("</USER_REQUEST>", "").strip()
                        # Lọc bỏ phần tiền tố kỹ thuật nếu có (hỗ trợ cả Unicode và không dấu)
                        clean_text = re.sub(r'\[(?:Từ điện thoại|T[^\-\]]+)\s*-\s*[^\]]+\]:\s*', '', clean_text)
                        clean_text = re.sub(r'<ADDITIONAL_METADATA>[\s\S]*?</ADDITIONAL_METADATA>', '', clean_text)
                        clean_text = re.sub(r'The current local time is:[\s\S]*', '', clean_text).strip()
                        if clean_text:
                            messages.append({"type": "user", "content": clean_text})
                    elif m_type == "PLANNER_RESPONSE":
                        # Chỉ lấy những phản hồi thực sự có text
                        clean_res = content.strip()
                        if len(clean_res) > 0 and not clean_res.startswith("call_"):
                            messages.append({"type": "agent", "content": clean_res})
                except Exception:
                    continue
    except Exception as e:
        print(f"[Transcript Error]: {e}")
        return []

    return messages[-limit:]

def append_to_transcript(convo_id: str, prompt: str, reply: str, user_email: str):
    """
    Ghi đồng bộ trực tiếp câu lệnh từ điện thoại và phản hồi thực thi vào transcript.jsonl
    để trên Antigravity PC cũng lập tức nhìn thấy và lưu trữ lịch sử 100%!
    """
    transcript_file = os.path.join(BRAIN_DIR, convo_id, ".system_generated", "logs", "transcript.jsonl")
    os.makedirs(os.path.dirname(transcript_file), exist_ok=True)

    last_step = 1000
    if os.path.exists(transcript_file):
        try:
            with open(transcript_file, "r", encoding="utf-8", errors="replace") as f:
                lines = [l for l in f if l.strip()]
                if lines:
                    last_obj = json.loads(lines[-1])
                    last_step = int(last_obj.get("step_index", 1000))
        except Exception:
            pass

    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    user_entry = {
        "step_index": last_step + 1,
        "source": "USER_EXPLICIT",
        "type": "USER_INPUT",
        "status": "DONE",
        "created_at": now_iso,
        "content": f"<USER_REQUEST>\n[Từ điện thoại - {user_email}]: {prompt}\n</USER_REQUEST>"
    }

    agent_entry = {
        "step_index": last_step + 2,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "created_at": now_iso,
        "content": reply
    }

    try:
        with open(transcript_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(user_entry, ensure_ascii=False) + "\n")
            f.write(json.dumps(agent_entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[Append Transcript Error]: {e}")

_cached_rpc = {
    "port": None,
    "csrf": None,
    "last_checked": 0
}

def get_live_language_server_rpc():
    """Tự động phát hiện port và CSRF token của language_server.exe đang chạy trên PC"""
    global _cached_rpc
    now = time.time()
    if _cached_rpc["port"] and _cached_rpc["csrf"] and (now - _cached_rpc["last_checked"] < 15):
        return _cached_rpc["port"], _cached_rpc["csrf"]

    try:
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
            
            ns = subprocess.check_output(f'netstat -ano | findstr {pid}', shell=True, text=True)
            for line in ns.splitlines():
                parts = line.split()
                if len(parts) >= 4 and parts[3] == 'LISTENING':
                    addr = parts[1]
                    port = addr.split(':')[-1]
                    _cached_rpc["port"] = port
                    _cached_rpc["csrf"] = csrf
                    _cached_rpc["last_checked"] = now
                    return port, csrf
    except Exception as e:
        print(f"[LanguageServer RPC Detect Error]: {e}")

    return _cached_rpc.get("port", "55127"), _cached_rpc.get("csrf", "b43177f7-5e0d-4c60-a227-a15f79bdb7cf")

def send_user_message_to_agent(cascade_id: str, prompt: str, media_path: str = None):
    """
    Kích hoạt THẬT con Agent Antigravity tương ứng trên PC qua Connect-RPC:
    Bắn prompt trực tiếp vào core LLM, Agent trên PC thức dậy, nhận lệnh và chạy tool thật.
    Hỗ trợ gửi kèm đường dẫn hình ảnh (Media/Image).
    """
    port, csrf = get_live_language_server_rpc()
    if not port or not csrf:
        return False, "Không tìm thấy Antigravity Language Server RPC"

    url = f"https://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/SendUserCascadeMessage"
    headers = {
        "Content-Type": "application/json",
        "X-Codeium-Csrf-Token": csrf,
        "Connect-Protocol-Version": "1"
    }

    items = [{"text": prompt}]
    if media_path and os.path.exists(media_path):
        ext = os.path.splitext(media_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        items.append({
            "media": {
                "mimeType": mime,
                "uri": media_path.replace("\\", "/")
            }
        })

    payload = {
        "cascadeId": cascade_id,
        "items": items
    }

    ctx = ssl._create_unverified_context()
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            if resp.status == 200:
                print(f"[Antigravity Core RPC] 🚀 Đã bắn lệnh vào Antigravity PC thành công cho Agent: {cascade_id}")
                return True, "Success"
            return False, f"RPC Status: {resp.status}"
    except Exception as e:
        print(f"[Antigravity Core RPC Error]: {e}")
        return False, str(e)

def get_latest_agent_response_from_transcript(convo_id: str):
    """Lấy nội dung câu trả lời cuối cùng của Agent từ transcript.jsonl"""
    transcript_file = os.path.join(BRAIN_DIR, convo_id, ".system_generated", "logs", "transcript.jsonl")
    if not os.path.exists(transcript_file):
        return None
    try:
        with open(transcript_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        for line in reversed(lines):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if obj.get("type") == "PLANNER_RESPONSE" and obj.get("source") == "MODEL":
                    content = (obj.get("content") or "").strip()
                    if content and not content.startswith("call_"):
                        return content
            except Exception:
                continue
    except Exception as e:
        print(f"[Read Latest Response Error]: {e}")
    return None

def dispatch_command_to_agent(convo_id: str, prompt: str, user_email: str, image_base64: str = None, image_name: str = None):
    """
    Tiếp nhận mệnh lệnh từ điện thoại và kích hoạt Antigravity thật trên PC:
    1. Tìm tên Agent tương ứng trong Conversation Tree.
    2. Bắn lệnh trực tiếp qua Connect-RPC SendUserCascadeMessage để Antigravity PC thức dậy thực thi.
    3. Hỗ trợ tiếp nhận hình ảnh từ điện thoại, lưu vào .user_uploaded và chuyển cho Agent nhìn thấy.
    4. Chờ phản hồi thực tế từ Agent và trả về cho ứng dụng điện thoại.
    """
    convo_tree = get_synced_antigravity_tree()
    agent_title = "Antigravity Agent"
    for p in convo_tree["pinned"]:
        if p["id"] == convo_id:
            agent_title = p["title"]
            break
    if agent_title == "Antigravity Agent":
        for p_list in convo_tree["projects"].values():
            for item in p_list:
                if item["id"] == convo_id:
                    agent_title = item["title"]
                    break

    agent_lower = agent_title.lower()
    p_lower = prompt.lower()
    
    # Ghi nhận trạng thái phản hồi trước khi gửi lệnh để phát hiện câu trả lời mới
    prev_response = get_latest_agent_response_from_transcript(convo_id)

    # Xử lý tệp hình ảnh đính kèm nếu có
    saved_img_path = None
    if image_base64:
        try:
            import base64
            if "," in image_base64:
                b64_data = image_base64.split(",", 1)[1]
            else:
                b64_data = image_base64
            img_bytes = base64.b64decode(b64_data)

            upload_dir = os.path.join(BRAIN_DIR, convo_id, ".user_uploaded")
            os.makedirs(upload_dir, exist_ok=True)
            ts = int(time.time() * 1000)
            ext = os.path.splitext(image_name)[1] if image_name else ".png"
            if not ext:
                ext = ".png"
            filename = f"media_{ts}{ext}"
            saved_img_path = os.path.join(upload_dir, filename)
            with open(saved_img_path, "wb") as f:
                f.write(img_bytes)
            print(f"[Remote Image Upload] 📷 Đã lưu hình ảnh từ điện thoại vào: {saved_img_path}")
        except Exception as e:
            print(f"[Image Save Error]: {e}")

    # 1. TỰ ĐỘNG NHẬN DIỆN Ý ĐỊNH & BẮN LỆNH THỰC TẾ QUA CONNECT-RPC VÀO ANTIGRAVITY ENGINE
    p_clean = prompt.strip()
    p_check = p_clean.lower()

    if any(k in p_check for k in ["tạo hình", "vẽ hình", "vẽ ảnh", "tạo ảnh"]):
        formatted_prompt = f"Yêu cầu tạo hình ảnh: {p_clean}. Hãy kích hoạt công cụ hoặc tác nhân tạo hình ảnh (image-generator) để tạo hình theo yêu cầu."
    elif any(k in p_check for k in ["tạo video", "làm video"]):
        formatted_prompt = f"Yêu cầu tạo video: {p_clean}. Hãy phân tích và tiến hành quy trình tạo video theo yêu cầu."
    elif any(k in p_check for k in ["báo cáo", "tình hình", "trạng thái", "tiến độ"]):
        formatted_prompt = f"Yêu cầu báo cáo: {p_clean}. Hãy tổng hợp dữ liệu thực tế và báo cáo ngắn gọn, rõ ràng."
    elif any(k in p_check for k in ["chạy dàn x", "chạy 7 acc", "tăng trưởng x", "đăng bài x", "omni x"]):
        formatted_prompt = f"Yêu cầu vận hành dàn 7 Acc X: {p_clean}. Hãy kích hoạt tiến trình tăng trưởng dàn tài khoản X với nội dung độc bản từ OMNI AI và tuân thủ bộ quy tắc an toàn chống spam."
    else:
        formatted_prompt = p_clean

    if saved_img_path:
        norm_path = saved_img_path.replace("\\", "/")
        if not p_clean:
            formatted_prompt = f"Người dùng đã gửi 1 hình ảnh từ điện thoại:\n- Đường dẫn tệp: {norm_path}\nHãy sử dụng công cụ đọc tệp (read_file) để quan sát và phân tích hình ảnh này, sau đó báo cáo hoặc thực thi công việc tương ứng."
        else:
            formatted_prompt = f"{formatted_prompt}\n\n[Hình ảnh đính kèm từ điện thoại]:\n- Đường dẫn tệp: {norm_path}\nHãy đọc hình ảnh trên (qua read_file) và kết hợp với chỉ thị của người dùng để thực thi."

    rpc_ok, rpc_err = send_user_message_to_agent(convo_id, formatted_prompt, media_path=saved_img_path)

    reply = ""
    if rpc_ok:
        # Agent trên PC đã nhận được lệnh và bắt đầu suy nghĩ, chạy tool
        # Đợi tối đa 4 giây để bắt câu trả lời đầu tiên nếu Agent phản hồi nhanh
        for _ in range(8):
            time.sleep(0.5)
            new_resp = get_latest_agent_response_from_transcript(convo_id)
            if new_resp and new_resp != prev_response:
                reply = new_resp
                break

        if not reply:
            reply = f"⚡ **[Agent: {agent_title}]** Đã tiếp nhận chỉ thị: '*{prompt}*'. Antigravity đang suy nghĩ và thực thi các công cụ trên máy tính PC..."
    else:
        reply = f"⚠️ Không thể kết nối tới Antigravity Language Server ({rpc_err}). Vui lòng kiểm tra tiến trình Antigravity trên PC."

    # 2. Ghi vào nhật ký điều phối tập trung hiển thị trên PC Host Manager
    dispatch_log_file = os.path.join(APP_DATA_DIR, "remote_dispatched_commands.json")
    logs = []
    if os.path.exists(dispatch_log_file):
        try:
            with open(dispatch_log_file, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = []

    log_entry = {
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S %d/%m/%Y"),
        "conversation_id": convo_id,
        "agent_name": agent_title,
        "user_email": user_email,
        "prompt": prompt,
        "reply_preview": reply[:150],
        "status": "executing" if rpc_ok else "failed"
    }
    logs.insert(0, log_entry)
    try:
        with open(dispatch_log_file, "w", encoding="utf-8") as f:
            json.dump(logs[:50], f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    return {
        "success": True,
        "conversation_id": convo_id,
        "agent_name": agent_title,
        "reply": reply
    }
