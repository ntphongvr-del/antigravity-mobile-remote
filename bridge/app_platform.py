import os
import sys
import hashlib
import urllib.request
import subprocess

OFFICIAL_CLOUDFLARED_URL_WIN = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
OFFICIAL_CLOUDFLARED_URL_LINUX = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
OFFICIAL_CLOUDFLARED_URL_DARWIN = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-amd64"

# Official Release SHA256 for cloudflared v2026.10.5
KNOWN_CLOUDFLARED_SHA256 = {
    "windows-amd64": "db4e4c413612a0916f3e1679d3caaf376f94911952d163028fb726fb2e0516a9",
}

def get_app_dir() -> str:
    """
    Returns the persistent application root directory (%LOCALAPPDATA%\\AntigravityRemote).
    Falls back to ~/.antigravity-remote on non-Windows platforms.
    """
    if os.environ.get("AMR_APP_DIR"):
        p = os.environ["AMR_APP_DIR"]
        os.makedirs(p, exist_ok=True)
        return p

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        p = os.path.join(local_app_data, "AntigravityRemote")
        os.makedirs(p, exist_ok=True)
        return p

    user_home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    p = os.path.join(user_home, ".antigravity-remote")
    os.makedirs(p, exist_ok=True)
    return p

def get_data_dir() -> str:
    """
    Returns data/ directory under %LOCALAPPDATA%\\AntigravityRemote\\data.
    Supports AMR_DATA_DIR override for isolated testing.
    """
    if os.environ.get("AMR_DATA_DIR"):
        p = os.environ["AMR_DATA_DIR"]
        os.makedirs(p, exist_ok=True)
        return p

    app_dir = get_app_dir()
    data_dir = os.path.join(app_dir, "data")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir

def verify_cloudflared_checksum(file_path: str, expected_sha256: str) -> bool:
    """
    Verifies the SHA-256 checksum of the specified file against expected_sha256.
    Returns True if valid, False if mismatched, missing, or corrupted.
    """
    if not file_path or not os.path.exists(file_path):
        return False
    if not expected_sha256:
        return True

    h = hashlib.sha256()
    try:
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        actual = h.hexdigest().lower()
        return actual == expected_sha256.strip().lower()
    except Exception:
        return False

def ensure_cloudflared(dest_dir: str = None, expected_sha256: str = None, download_url: str = None) -> str:
    """
    Ensures cloudflared is present and verified.
    Downloads from official GitHub release on first run. Rejects tampered files.
    """
    if dest_dir is None:
        dest_dir = get_app_dir()
    os.makedirs(dest_dir, exist_ok=True)

    bin_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    target_path = os.path.join(dest_dir, bin_name)

    if expected_sha256 is None and os.name == "nt":
        expected_sha256 = KNOWN_CLOUDFLARED_SHA256.get("windows-amd64")

    # If file exists, verify integrity
    if os.path.exists(target_path):
        if expected_sha256:
            if verify_cloudflared_checksum(target_path, expected_sha256):
                return target_path
            else:
                try:
                    os.remove(target_path)
                except Exception:
                    pass
                raise ValueError(f"SHA-256 verification failed for cloudflared: {target_path} is tampered or corrupted")
        return target_path

    # Download from official source
    if not download_url:
        if sys.platform == "win32":
            download_url = OFFICIAL_CLOUDFLARED_URL_WIN
        elif sys.platform == "darwin":
            download_url = OFFICIAL_CLOUDFLARED_URL_DARWIN
        else:
            download_url = OFFICIAL_CLOUDFLARED_URL_LINUX

    tmp_path = target_path + ".download"
    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": "AntigravityRemote/1.4.0"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(tmp_path, "wb") as out:
            for chunk in iter(lambda: resp.read(65536), b""):
                out.write(chunk)

        if expected_sha256 and not verify_cloudflared_checksum(tmp_path, expected_sha256):
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise ValueError(f"Downloaded cloudflared failed SHA-256 checksum verification: expected {expected_sha256}")

        os.replace(tmp_path, target_path)
        try:
            os.chmod(target_path, 0o755)
        except Exception:
            pass
        return target_path
    except Exception as e:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        raise e

def get_startup_shortcut_path() -> str:
    appdata = os.environ.get("APPDATA")
    if not appdata or os.name != "nt":
        return ""
    startup_dir = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    return os.path.join(startup_dir, "AntigravityRemote.lnk")

def get_startup_status() -> dict:
    """Checks whether 'Start with Windows' shortcut exists."""
    if os.name != "nt":
        return {"enabled": False, "supported": False}
    p = get_startup_shortcut_path()
    return {"enabled": bool(p and os.path.exists(p)), "supported": True}

def set_startup_status(enabled: bool, target_path: str = None) -> bool:
    """Creates or removes 'Start with Windows' shortcut."""
    if os.name != "nt":
        return False
    p = get_startup_shortcut_path()
    if not p:
        return False

    if not enabled:
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                return False
        return True

    # Enabled: Create shortcut
    if not target_path:
        target_path = sys.executable

    startup_dir = os.path.dirname(p)
    os.makedirs(startup_dir, exist_ok=True)

    ps_script = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{p}'); "
        f"$s.TargetPath = '{target_path}'; "
        f"$s.WorkingDirectory = '{os.path.dirname(target_path)}'; "
        f"$s.Save()"
    )
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=10)
        return res.returncode == 0 and os.path.exists(p)
    except Exception:
        return False

def is_antigravity_ide_running() -> bool:
    """Detects whether Antigravity LanguageServer or database is active on PC."""
    try:
        from bridge.rpc_client import get_live_language_server_rpc
        port, csrf = get_live_language_server_rpc()
        if port and csrf:
            return True
    except Exception:
        pass

    user_home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    db_path = os.path.join(user_home, ".gemini", "antigravity", "conversation_summaries.db")
    return os.path.exists(db_path)
