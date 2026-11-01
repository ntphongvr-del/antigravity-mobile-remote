import os
import sys
import hashlib
import urllib.request

# Pinned Cloudflare Tunnel version (Latest stable release)
CLOUDFLARED_VERSION = "2026.10.7"

# Official Release SHA-256 hashes per platform for pinned version
KNOWN_CLOUDFLARED_SHA256 = {
    "windows-amd64": "2493dbc168923bb3e59e5e7716f71deced92992eea9acd6e9d74f84ac7751343",
    "linux-amd64": "1f99fb518b83dec2ba8d870a7cc991d82a77e6196295a3d2754ba17ab9f91872",
    "darwin-amd64": "5c55e77da7012cebca19170357e196176c48c9647cc2ead404702fa125ddbd86",
}

KNOWN_CLOUDFLARED_ARCHIVE_SHA256 = {
    "darwin-amd64": "02f3edfd87684dd5b705607688e4eb4b323f6e777b81e7b3a85af556aa356848",
}

CLOUDFLARED_ASSETS = {
    "windows-amd64": "cloudflared-windows-amd64.exe",
    "linux-amd64": "cloudflared-linux-amd64",
    "darwin-amd64": "cloudflared-darwin-amd64.tgz",
}

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "AntigravityRemote"


def get_platform_key() -> str:
    """Returns canonical platform key (e.g. windows-amd64, linux-amd64, darwin-amd64)."""
    p = sys.platform
    if p == "win32":
        return "windows-amd64"
    elif p == "darwin":
        return "darwin-amd64"
    elif p.startswith("linux"):
        return "linux-amd64"
    return f"{p}-amd64"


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

    # Migrate legacy data from repo or cwd data/ directory if present
    repo_data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    if os.path.exists(repo_data_dir) and os.path.abspath(repo_data_dir) != os.path.abspath(data_dir):
        for fname in ["remote_paired_devices.json", "watchdog_settings.json"]:
            src = os.path.join(repo_data_dir, fname)
            dst = os.path.join(data_dir, fname)
            if os.path.exists(src):
                try:
                    if not os.path.exists(dst) or os.path.getsize(dst) <= 2:
                        import shutil
                        shutil.copy2(src, dst)
                except Exception:
                    pass

    return data_dir


def verify_cloudflared_checksum(file_path: str, expected_sha256: str) -> bool:
    """
    Verifies the SHA-256 checksum of the specified file against expected_sha256.
    Returns True if valid, False if mismatched, missing, corrupted, or expected_sha256 is empty.
    """
    if not file_path or not os.path.exists(file_path):
        return False
    if not expected_sha256 or not expected_sha256.strip():
        return False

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
    Downloads from official pinned GitHub release on first run. Rejects tampered files.
    Refuses to download if no trusted SHA-256 hash is known for the platform.
    """
    if dest_dir is None:
        dest_dir = get_app_dir()
    os.makedirs(dest_dir, exist_ok=True)

    platform_key = get_platform_key()
    bin_name = "cloudflared.exe" if platform_key.startswith("windows") else "cloudflared"
    target_path = os.path.join(dest_dir, bin_name)

    if expected_sha256 is None:
        expected_sha256 = KNOWN_CLOUDFLARED_SHA256.get(platform_key)
        if not expected_sha256:
            raise ValueError(
                f"No trusted cloudflared SHA-256 hash known for platform '{platform_key}'; refusing unverified download"
            )

    # If file exists, verify integrity
    if os.path.exists(target_path):
        if not expected_sha256:
            raise ValueError("Cannot verify existing cloudflared: expected_sha256 is empty")
        if verify_cloudflared_checksum(target_path, expected_sha256):
            return target_path
        else:
            try:
                os.remove(target_path)
            except Exception:
                pass
            raise ValueError(f"SHA-256 verification failed for cloudflared: {target_path} is tampered or corrupted")

    # If expected_sha256 is empty, refuse to download
    if not expected_sha256:
        raise ValueError(
            f"No trusted cloudflared SHA-256 hash provided for platform '{platform_key}'; refusing unverified download"
        )

    # Versioned download from official Cloudflare releases
    if not download_url:
        asset_name = CLOUDFLARED_ASSETS.get(platform_key)
        if not asset_name:
            raise ValueError(f"No official cloudflared asset known for platform '{platform_key}'")
        download_url = f"https://github.com/cloudflare/cloudflared/releases/download/{CLOUDFLARED_VERSION}/{asset_name}"

    tmp_path = target_path + ".download"
    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": "AntigravityRemote/1.4.0"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(tmp_path, "wb") as out:
            for chunk in iter(lambda: resp.read(65536), b""):
                out.write(chunk)

        is_archive = download_url.endswith(".tgz") or tmp_path.endswith(".tgz")
        expected_dl_sha = KNOWN_CLOUDFLARED_ARCHIVE_SHA256.get(platform_key, expected_sha256) if is_archive else expected_sha256

        if not verify_cloudflared_checksum(tmp_path, expected_dl_sha):
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            raise ValueError(f"Downloaded cloudflared failed SHA-256 checksum verification: expected {expected_dl_sha}")

        if is_archive:
            import tarfile
            with tarfile.open(tmp_path, "r:gz") as tar:
                if hasattr(tarfile, "data_filter"):
                    tar.extractall(path=dest_dir, filter="data")
                else:
                    tar.extractall(path=dest_dir)
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            # Verify extracted binary
            if not verify_cloudflared_checksum(target_path, expected_sha256):
                if os.path.exists(target_path):
                    try:
                        os.remove(target_path)
                    except Exception:
                        pass
                raise ValueError(f"Extracted cloudflared binary failed SHA-256 checksum verification: expected {expected_sha256}")
        else:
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


def get_startup_status() -> dict:
    """Checks whether 'Start with Windows' is configured in registry."""
    if os.name != "nt":
        return {"enabled": False, "supported": False}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, RUN_VALUE_NAME)
            return {"enabled": bool(val), "supported": True, "command": str(val)}
    except FileNotFoundError:
        return {"enabled": False, "supported": True}
    except Exception:
        return {"enabled": False, "supported": False}


def set_startup_status(enabled: bool, target_path: str = None) -> bool:
    """Creates or removes 'Start with Windows' registry entry in HKCU\\...\\Run without PowerShell string interpolation."""
    if os.name != "nt":
        return False
    try:
        import winreg
        if not enabled:
            try:
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, RUN_VALUE_NAME)
            except FileNotFoundError:
                pass
            return True

        if not target_path:
            if getattr(sys, "frozen", False):
                target_path = sys.executable
            else:
                # Build path from the directory of this file (repo root), not cwd
                repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                script_path = os.path.join(repo_root, "start_bridge.py")
                target_path = f'"{sys.executable}" "{script_path}"'

        val_str = target_path.strip()
        if not (val_str.startswith('"') and val_str.endswith('"')):
            val_str = f'"{val_str}"'

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, RUN_VALUE_NAME, 0, winreg.REG_SZ, val_str)
        return True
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
