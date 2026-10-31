# 🌌 Antigravity Mobile Remote (Ultra-Lightweight)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python: 3.10+](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![APK Size](https://img.shields.io/badge/APK_Size-~41_KB-brightgreen.svg)]()
[![Zero Config](https://img.shields.io/badge/Setup-Zero_Config-orange.svg)]()
[![Connect-RPC](https://img.shields.io/badge/Protocol-Connect--RPC-purple.svg)]()

> **The ultra-lightweight, zero-setup mobile companion & remote controller for Google Antigravity IDE.**  
> Monitor, stream thinking logs, and trigger agent executions directly from your phone over 4G/5G.

<p align="center">
  <img src="screenshot.png" width="820" alt="Antigravity Mobile Remote UI Preview" />
</p>

---

## ✨ Key Features

- 📷 **Instant QR Code Pairing (New in v1.1):** Auto-renders an ASCII QR code in your PC terminal and a live dynamic QR in the Host Manager (`/host`). Just scan with your phone camera to pair immediately—zero typing required even when tunnel URLs rotate!
- 📱 **Native Android APK (~41 KB):** Microscopic footprint, instant launch, zero battery drain. Features built-in server URL persistence and seamless server switching.
- 🌐 **Cross-Platform PWA:** Works out-of-the-box on iOS (Safari) and Android (Chrome) without installation. Supports "Add to Home Screen" for a full-screen standalone experience.
- ⚡ **Direct Connect-RPC Execution:** Messages dispatched from mobile pipe straight into Antigravity's local Language Server on PC (`LanguageServerService/SendUserCascadeMessage`), waking up the agent instantly.
- 📡 **Live Trajectory Streaming:** Real-time bidirectional streaming of agent thinking phases, tool calls, bash execution logs, and Markdown responses.
- 📂 **Dynamic Workspace Auto-Sync:** Automatically scans and organizes PC project directories and active conversations into an intuitive mobile drawer.
- 🛡️ **Hardened Tunnel Security (New in v1.2.0):** Strict loopback isolation (Host control panel blocked over public tunnels), cryptographically secure pairing codes (secrets), 5-attempt brute-force auto-lockout, 5-minute code expiration, restricted CORS (no wildcard *), and mandatory X-Session-Token authentication for all agent actions.
- 🔒 **Private & Secure Transport:** TLS-encrypted transport via Cloudflare Quick Tunnels or local Wi-Fi, fortified with token-based session authentication and local-only PC host isolation.

---

## 🏛️ System Architecture

```
+-----------------------------------+        Cloudflare Secure Tunnel        +-----------------------------------+
|       📱 Mobile Device (5G/WiFi)   | <===================================> |          💻 Host PC / Laptop      |
|                                   |                                       |                                   |
|  - Native APK (WebView Wrapper)   |                                       |  - start_bridge.py (Port 5678)    |
|  - Standalone PWA (Dark Cyber UI) |                                       |  - Connect-RPC Client             |
|  - Realtime Chat & Task Stream    |                                       |  - Antigravity Language Server    |
+-----------------------------------+                                       +-----------------------------------+
                                                                                               |
                                                                                               v
                                                                             [ Antigravity Core Agent on PC ]
                                                                             (Code editing, terminal, tools)
```

---

## 🛡️ Security Architecture & Hardening (v1.2.0)

Version 1.2.0 introduces a comprehensive zero-trust security overhaul to ensure safe operation over public Cloudflare Quick Tunnels:

| Threat Vector | Mitigation Strategy in v1.2.0 |
| :--- | :--- |
| **Unauthorized Host Access** | PC manager endpoints (/host, /api/remote/pc/pending-requests) strictly verify local PC loopback socket (127.0.0.1) and reject any requests containing Cloudflare tunnel headers (CF-Ray, CF-Connecting-IP). |
| **Token Storage & Hashing** | Session tokens are never stored in plaintext on disk; only their SHA-256 digests are persisted, with a strict 30-day idle expiry policy. |
| **Brute-Force & Rate Limiting** | Pairing codes are generated via secrets.randbelow (CSPRNG), expire after **5 minutes**, and are auto-purged after **5 failed attempts**. An IP rate limiter caps requests to **10 req/min**. |
| **Payload Flooding** | Bridge server strictly caps incoming HTTP POST bodies to 10 MB, immediately rejecting oversized payloads with HTTP **413 Payload Too Large**. |
| **Input Validation** | Strict regex validation enforced server-side for conversation_id (^[A-Za-z0-9_-]{1,128}$) and email addresses to stop path traversal and command injection. |
| **Stored XSS Prevention** | All dynamic fields in PC host manager (email, device_name, prompt, 
eply) are escaped before rendering; inline onclick handlers replaced with data-* event delegation. |
| **Cross-Origin Attacks** | Wildcard * CORS has been removed. Only explicit localhost and active Cloudflare tunnel origins are accepted. |
| **Automated Verification** | All security invariants are continuously validated via automated regression tests in [	est_security.py](test_security.py). |

---

## 🚀 Quick Start Guide

### 1. Host PC Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/ntphongvr-del/antigravity-mobile-remote.git
   cd antigravity-mobile-remote
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Launch the Bridge Server:**
   - **Windows:** Double-click [`run_bridge.bat`](run_bridge.bat) (or run `python start_bridge.py`).
   - **Linux / macOS:** Run `python3 start_bridge.py`.

4. The console will display your secure tunnel URL and local QR access:
   ```text
   ========================================================================
   🎉 ANTIGRAVITY MOBILE BRIDGE READY!
   ========================================================================
   📱 MOBILE CONNECT LINK (.APK / Safari / Chrome):
      https://xxxx-xxxx.trycloudflare.com
   ========================================================================
   ```

---

### 2. Mobile Device Setup

#### Option A: Native Android APK (Recommended)
1. Download [`android/Antigravity_Remote.apk`](android/Antigravity_Remote.apk) and install on your Android device (~41 KB).
2. Open the app, paste your PC bridge link into the input field, and tap **Connect & Sync**.
3. The app saves your connection configuration and takes you directly into your Antigravity workspace.

#### Option B: Web App / iOS Safari (PWA)
1. Open Safari on iPhone or Chrome on Android.
2. Navigate to your bridge tunnel link with `/remote` (e.g., `https://xxxx.trycloudflare.com/remote`).
3. Tap **Share** -> **Add to Home Screen** to run in standalone full-screen mode.

---

## 🛠️ Building the Android APK from Source

To customize the Java source code or rebuild the microscopic APK:

```bash
cd android
python build_apk.py
```

*The build script compiles resources, compiles Java bytecode, packages DEX, aligns with `zipalign`, and signs the APK with release keys in under 5 seconds!*

---

## 📂 Project Structure

```text
antigravity-mobile-remote/
├── bridge/                       # Core Bridge Server running on PC
│   ├── antigravity_sync.py      # Conversation trajectory & workspace scanner
│   ├── pairing_manager.py       # Session token & device pairing authentication
│   ├── remote_routes.py         # HTTP REST & SSE streaming endpoints
│   └── rpc_client.py            # Connect-RPC client for LanguageServerService
├── web/                          # Mobile Web UI & Assets
│   ├── host_manager.html        # PC-side pairing management & QR display
│   ├── marked.min.js            # High-performance Markdown renderer
│   ├── mobile_app.html          # Cyberpunk dark responsive mobile interface
│   └── qrcode.png               # Quick pairing QR code asset
├── android/                      # Native Android Client
│   ├── res/                     # High-DPI icons, themes, layouts
│   ├── src/                     # Lightweight Java WebView wrapper
│   ├── AndroidManifest.xml      # Hardware acceleration & network permissions
│   ├── build_apk.py             # Zero-Gradle automated build toolchain
│   └── Antigravity_Remote.apk   # Pre-compiled release APK (~41 KB)
├── start_bridge.py               # Main entrypoint for bridge & tunnel manager
├── run_bridge.bat                # 1-click Windows starter script
├── requirements.txt              # Python requirements
├── LICENSE                       # MIT License
└── README.md                     # Documentation
```

---

## 📄 License

This project is licensed under the [MIT License](LICENSE) - feel free to use, modify, and contribute!
