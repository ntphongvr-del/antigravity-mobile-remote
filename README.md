# Antigravity Mobile Remote

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/ntphongvr-del/antigravity-mobile-remote?color=blue)](https://github.com/ntphongvr-del/antigravity-mobile-remote/releases)
[![Build & Test](https://github.com/ntphongvr-del/antigravity-mobile-remote/actions/workflows/test.yml/badge.svg)](https://github.com/ntphongvr-del/antigravity-mobile-remote/actions/workflows/test.yml)
[![APK Size](https://img.shields.io/badge/APK_Size-~49_KB-brightgreen.svg)]()

> Ultra-lightweight mobile companion for Google Antigravity IDE. Watch the agent, stream thinking logs, approve or reject commands, and send new tasks from your phone — without opening the laptop.

Current release: **v1.4.0**. A Vietnamese guide is in [README.vi.md](README.vi.md).

<p align="center">
  <img src="screenshot.png" width="820" alt="Antigravity Mobile Remote UI" />
</p>

## What it does

A small Python bridge runs next to Antigravity on your PC and talks to the IDE over its local Connect-RPC language server (`LanguageServerService/SendUserCascadeMessage` and related methods). Your phone connects through a Cloudflare Quick Tunnel (or, optionally, the local network). After a one-time QR + 6-digit pairing, you can:

- Send a message that starts or continues a Cascade run
- Watch conversation state (`running`, `waiting_approval`, `done`, `error`) and thinking logs
- Review pending terminal commands or file diffs, then **approve**, **reject**, or **stop** the agent
- Get a phone notification when a run finishes or needs a decision (native Android service, or in-page toasts in the PWA)
- Use the **watchdog** to notice a cancelled, stalled, looping, or long-waiting run — alerts only; it never sends a message or approves a command on its own

Destructive commands (`rm -rf`, `git reset --hard`, `del /f`, format, and similar) need an explicit second confirmation. Admin pages (`/host`, startup toggle, code generation, device revoke) are bound to loopback (`127.0.0.1`) and are not exposed through the tunnel.

## Why this fits an AI-agent builder

Antigravity is an AI coding IDE. The hard part of leaving an agent running is not starting it — it is staying in the loop when it asks for approval, gets stuck, or finishes. This project is the remote control for that loop: a Connect-RPC bridge, a pairing and session model, a pending-approval inbox, and a watchdog that watches the agent’s trajectory. It is infrastructure for working with an agent, not a wrapper that pretends to be one.

## Quick start (Windows)

No Python install is required if you use the release binary.

1. Download [`AntigravityRemote.exe`](https://github.com/ntphongvr-del/antigravity-mobile-remote/releases) and run it. On first launch it downloads and SHA-256-checks the official `cloudflared` binary into `%LOCALAPPDATA%\AntigravityRemote\`.
2. Leave Google Antigravity open with a project window. The console shows a pairing QR code, the tunnel URL, and the local Host Manager at `http://localhost:5678/host`.
3. Scan the QR code (iOS Safari or Android Chrome) or open the tunnel URL. Enter your email on the phone, then type the 6-digit code that appears on the PC (or in Host Manager).

### Requirements

- **PC:** Windows 10/11 (64-bit) via the exe, or Windows/Linux/macOS via Python source
- **IDE:** Google Antigravity running on the PC
- **Phone:** Android 8.0+ (native APK of about 49 KB, or Chrome) or iOS 14+ (Safari, “Add to Home Screen” PWA)
- **Network:** Internet on both sides. No port forwarding or static IP. Optional `--lan` / `AMR_LAN=1` listens on the local network instead of loopback-only.

The signed Android APK is built as a thin WebView wrapper (changelog for v1.3.0 records a 48.79 KB signed release). It is published on GitHub Releases, not stored in this repo. You can also use the PWA in the browser with no install.

## Tech stack

- **Python 3** bridge (`start_bridge.py` plus `bridge/`) — HTTP server from the standard library; `qrcode` and `requests` are the only pip dependencies
- **Cloudflare Quick Tunnels** (`cloudflared`) for HTTPS remote access
- **Connect-RPC** to Antigravity’s language server on localhost
- Mobile UI: static HTML/JS PWA (`web/mobile_app.html`) and a loopback Host Manager (`web/host_manager.html`)
- Native Android wrapper (Java, `minSdk` 26) with a foreground notification service
- Optional Windows packaging with **PyInstaller**; tests and releases via **GitHub Actions**

Session tokens are hashed and stored under `%LOCALAPPDATA%\AntigravityRemote\data` (or the equivalent app-data directory on other platforms). Pairing is rate-limited; five failed code attempts lock that attempt out.

## Run from source

```bash
git clone https://github.com/ntphongvr-del/antigravity-mobile-remote.git
cd antigravity-mobile-remote
pip install -r requirements.txt
python start_bridge.py
```

Useful flags: `--lan` to bind `0.0.0.0`, `--no-tunnel` to skip Cloudflare. The default port is `5678` (`AMR_PORT` to change it).

Build the Android APK (needs `JAVA_HOME` and the Android SDK):

```bash
cd android
python build_apk.py
```

Package the Windows exe:

```bash
pip install pyinstaller
python -m PyInstaller --onefile --clean --name AntigravityRemote --icon "web/app_icon.ico" --add-data "web;web" --add-data "android/Antigravity_Remote.apk;android" start_bridge.py
```

The binary lands at `dist/AntigravityRemote.exe`.

CI: `.github/workflows/test.yml` runs unit and integration tests on Windows and Ubuntu. `.github/workflows/release.yml` builds the exe and APK when a `v*` tag is pushed.

## FAQ

**The console says “Antigravity not detected, open Antigravity IDE first”.**  
Open Antigravity with an active project window. The bridge then picks up the language-server port automatically.

**Why a 6-digit code?**  
Unknown phones cannot talk to your agent until you approve them on the PC. The code is shown only on the PC / Host Manager. A successful entry stores a session token.

**Start with Windows?**  
On the PC, open `http://localhost:5678/host` and enable “Start with Windows”. This writes a shortcut in your user Startup folder (off by default).

**Lost or stolen phone?**  
From the same Host Manager page, revoke the device. Its session token is dropped immediately.

## Security notes

- Remote API routes require a bearer token checked against hashed device records.
- Host and other admin routes reject non-local and tunneled requests.
- Pairing is rate-limited per IP; request bodies are size-capped.
- Traffic over the Cloudflare tunnel is HTTPS. Do not send secrets you would not put on a public tunnel.

## License

[MIT](LICENSE)
