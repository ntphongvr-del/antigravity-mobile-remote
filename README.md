# 🌌 Antigravity Mobile Remote (Ultra-Lightweight)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Release](https://img.shields.io/github/v/release/ntphongvr-del/antigravity-mobile-remote?color=blue)](https://github.com/ntphongvr-del/antigravity-mobile-remote/releases)
[![Build & Test](https://github.com/ntphongvr-del/antigravity-mobile-remote/actions/workflows/test.yml/badge.svg)](https://github.com/ntphongvr-del/antigravity-mobile-remote/actions/workflows/test.yml)
[![APK Size](https://img.shields.io/badge/APK_Size-~49_KB-brightgreen.svg)]()
[![Zero Config](https://img.shields.io/badge/Windows-One--Click_Exe-orange.svg)]()

> **The ultra-lightweight, zero-setup mobile companion & remote controller for Google Antigravity IDE.**  
> Monitor, stream thinking logs, review/approve commands, and trigger agent executions directly from your phone over 4G/5G.

[🇻🇳 Xem bản tiếng Việt tại đây (README.vi.md)](README.vi.md)

---

## 📸 Demo Preview

<!-- Placeholder for Demo GIF / Screenshots -->
<p align="center">
  <img src="screenshot.png" width="820" alt="Antigravity Mobile Remote UI Preview" />
</p>

---

## ⚡ 3-Step Quick Start (Windows)

No Python, Git, or complex configurations required for regular users!

1. **Download & Run `AntigravityRemote.exe`**:
   - Download the latest standalone [`AntigravityRemote.exe`](https://github.com/ntphongvr-del/antigravity-mobile-remote/releases) from GitHub Releases.
   - Run the executable. On first launch, it automatically downloads and verifies Cloudflare tunnel binaries into `%LOCALAPPDATA%\AntigravityRemote\`.
2. **Scan QR Code**:
   - The console terminal will display a live pairing QR code, your Cloudflare tunnel URL, and a link to your local Host Manager (`http://localhost:5678/host`).
   - Scan the QR code with your phone camera (iOS Safari or Android Chrome) or open the tunnel URL directly.
3. **Approve & Pair**:
   - When entering your email from your phone, check your PC screen (or the Host Manager window) for the 6-digit confirmation code.
   - Enter the code on your phone once to pair securely. You're connected!

---

## 📋 Requirements

- **PC Operating System:** Windows 10 / 11 (64-bit) or Linux/macOS (via Python source).
- **IDE:** Google Antigravity IDE running on PC.
- **Mobile Device:**
  - **Android:** Android 8.0+ (via ultra-lightweight Native APK `~49 KB` or Chrome).
  - **iOS:** iOS 14+ (Safari PWA with "Add to Home Screen").
- **Network:** Internet access for phone and PC (no port forwarding or static IP required; powered by Cloudflare Quick Tunnels).

---

## ✨ Key Features

- 🚀 **One-Click Windows Portable Exe:** Packaged as a single standalone `AntigravityRemote.exe`. Runs everywhere without installing Python or dependencies.
- 🔔 **Notify & Approve from Phone:** Lock your screen while the agent works. Get push-like notifications when cascades finish or request approvals (terminal commands, file changes). Approve, reject, or emergency-stop directly from your mobile lock screen / browser.
- 🛡️ **Strict Safeguards for Destructive Actions:** Destructive operations (`rm -rf`, `git reset --hard`, `del /f`, format commands) require explicit two-step user confirmation before execution.
- 📷 **Instant QR Code Pairing:** Dynamic QR code generation in both CLI terminal and Web Host Manager.
- 📱 **Microscopic Native APK (~49 KB):** Instant start, zero battery drain, hardware accelerated WebView wrapper.
- 🌐 **Cross-Platform PWA:** Full standalone app experience on iPhone Safari and Android browsers without installation.
- ⚡ **Direct Connect-RPC Execution:** Messages dispatched from mobile pipe straight into Antigravity's Language Server on PC (`LanguageServerService/SendUserCascadeMessage`), waking up the agent instantly.
- 🔒 **Private & Isolated:** Data stays in `%LOCALAPPDATA%\AntigravityRemote\data`. Administrative actions (`/host`, startup toggle, code generation, revocation) are strictly bound to local loopback (`127.0.0.1`).

---

## 🛠️ For Developers & Building from Source

### Running via Python
If you prefer running directly with Python:
```bash
git clone https://github.com/ntphongvr-del/antigravity-mobile-remote.git
cd antigravity-mobile-remote
pip install -r requirements.txt
python start_bridge.py
```

### Building `AntigravityRemote.exe` locally
```bash
pip install pyinstaller
python -m PyInstaller --onefile --clean --name AntigravityRemote --icon "web/app_icon.ico" --add-data "web;web" --add-data "android/Antigravity_Remote.apk;android" start_bridge.py
```
The executable will be located at `dist/AntigravityRemote.exe`.

### Building the Android APK
```bash
cd android
python build_apk.py
```
*Compiles resources, compiles Java bytecode, packages DEX, aligns with `zipalign`, and signs the APK with release keys in under 5 seconds!*

### GitHub Actions CI & Releases
Automated builds and tests run via GitHub Actions:
- `.github/workflows/test.yml`: Cross-platform unit & integration testing on Windows and Ubuntu.
- `.github/workflows/release.yml`: Automatic build of `AntigravityRemote.exe` and `Antigravity_Remote.apk` upon pushing a `v*` tag.
  - **Required Secrets (for signing the APK):**
    - `AMR_KEYSTORE_BASE64`: Base64 encoded release keystore file (`release.keystore`).
    - `AMR_KEYSTORE_PASSWORD`: Keystore & key alias password.
    - *(Note: If secrets are omitted, the workflow will automatically generate a self-signed release key for testing).*

---

## ❓ FAQ & Troubleshooting

### Q: The console displays "Antigravity not detected, open Antigravity IDE first"?
**A:** This indicates that Antigravity IDE is either closed or starting up. Make sure Google Antigravity IDE is open with an active project window. Once opened, the bridge will detect the active database and Language Server port automatically.

### Q: Why does my phone ask for a 6-digit code?
**A:** For security, unknown devices cannot access your PC agent. When you type your email on the phone, a 6-digit one-time code is generated exclusively on your PC screen and Host Manager (`http://localhost:5678/host`). Entering that code authorizes your phone and stores an encrypted session token.

### Q: How do I make the bridge start automatically with Windows?
**A:** Open `http://localhost:5678/host` in your browser on PC and check the toggle **"Khởi động cùng Windows" (Start with Windows)**. This creates a startup shortcut in your user Startup folder.

### Q: How do I revoke a lost or stolen phone?
**A:** Visit `http://localhost:5678/host` from your PC browser, find the device in the paired devices list, and click **"Ngắt kết nối" (Revoke)**. The device's session token will be immediately destroyed.

---

## 🔐 Security & Architecture Notes

- **Authorization:** Every remote endpoint requires a cryptographically random Bearer token verified against hashed records in `%LOCALAPPDATA%\AntigravityRemote\data`.
- **Loopback Protection:** All administrative endpoints (`/host`, `/api/remote/pc/*`, `/api/host/startup`) strictly reject any non-local or forwarded tunnel requests.
- **Rate Limits & Body Limits:** Pairing requests are rate-limited per IP, brute-force pairing is locked after 5 failed attempts, and payloads are strictly limited to prevent memory exhaustion attacks.
- **Traffic Encryption:** Cloudflare Quick Tunnels terminate HTTPS traffic. While remote communication over the tunnel uses standard TLS, do not transmit sensitive secrets over untrusted public tunnels.

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).
