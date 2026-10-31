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

- 🔔 **Notify & Approve from Phone (New in v1.3.0):** User gives a task from the phone, locks the screen, and gets a phone notification when (a) the agent finishes a turn, (b) the agent is waiting for user approval (command, file diff), or (c) the agent errors. From the notification/app, users can Approve, Reject, or Stop running cascades with strict safeguards for destructive commands.
- 📷 **Instant QR Code Pairing (New in v1.1):** Auto-renders an ASCII QR code in your PC terminal and a live dynamic QR in the Host Manager (`/host`). Just scan with your phone camera to pair immediately—zero typing required even when tunnel URLs rotate!
- 📱 **Native Android APK (~41 KB):** Microscopic footprint, instant launch, zero battery drain. Features built-in server URL persistence and seamless server switching.
- 🌐 **Cross-Platform PWA:** Works out-of-the-box on iOS (Safari) and Android (Chrome) without installation. Supports "Add to Home Screen" for a full-screen standalone experience.
- ⚡ **Direct Connect-RPC Execution:** Messages dispatched from mobile pipe straight into Antigravity's local Language Server on PC (`LanguageServerService/SendUserCascadeMessage`), waking up the agent instantly.
- 📡 **Live Trajectory Streaming:** Real-time bidirectional streaming of agent thinking phases, tool calls, bash execution logs, and Markdown responses.
- 📂 **Dynamic Workspace Auto-Sync:** Automatically scans and organizes PC project directories and active conversations into an intuitive mobile drawer.
- 🔒 **Private by default:** No telemetry and no central server of our own. Traffic between the phone and Cloudflare is HTTPS, but it is **not end-to-end encrypted**: Cloudflare terminates TLS and can see the traffic passing through the Quick Tunnel. Local Wi-Fi mode (`--lan`) is plain HTTP.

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
│   ├── agent_watcher.py         # Background state watcher & pending approval manager
│   ├── antigravity_sync.py      # Conversation trajectory & workspace scanner
│   ├── pairing_manager.py       # Session token & device pairing authentication
│   ├── remote_routes.py         # HTTP REST & SSE streaming endpoints
│   └── rpc_client.py            # Connect-RPC client for LanguageServerService
├── docs/
│   └── RPC_NOTES.md             # Antigravity Connect-RPC inspection notes
├── web/                          # Mobile Web UI & Assets
│   ├── host_manager.html        # PC-side pairing management & QR display
│   ├── marked.min.js            # High-performance Markdown renderer
│   ├── mobile_app.html          # Cyberpunk dark responsive mobile interface (Pending & Approve UI)
│   └── qrcode.png               # Quick pairing QR code asset
├── android/                      # Native Android Client
│   ├── res/                     # High-DPI icons, themes, layouts
│   ├── src/                     # Lightweight Java WebView wrapper & AgentNotificationService
│   ├── AndroidManifest.xml      # Hardware acceleration & network permissions
│   ├── build_apk.py             # Zero-Gradle automated build toolchain
│   └── Antigravity_Remote.apk   # Pre-compiled release APK (~48 KB)
├── tests/                        # Comprehensive security & v1.3.0 test suites
├── CHANGELOG.md                  # Release version history
├── start_bridge.py               # Main entrypoint for bridge & tunnel manager
├── run_bridge.bat                # 1-click Windows starter script
├── requirements.txt              # Python requirements
├── LICENSE                       # MIT License
└── README.md                     # Documentation
```

---

## 📄 License

This project is licensed under the [MIT License](LICENSE) - feel free to use, modify, and contribute!


## 🔐 Security

- **Anyone who holds a valid session token can drive your Antigravity agent, and the agent can run terminal commands on your PC.** Treat paired devices like admin access.
- The bridge listens on `127.0.0.1` only by default. `python start_bridge.py --lan` (or `AMR_LAN=1`) binds `0.0.0.0` for Wi-Fi use. Use it only on a trusted network, because it is plain HTTP.
- The PC-only pages and APIs (`/host`, pending codes, device list, revoke, tunnel info) answer only to requests from `127.0.0.1`/`::1` that do not come through the Cloudflare tunnel.
- Pairing codes are 6 random digits from `secrets`. They expire after 5 minutes and are destroyed after 5 wrong attempts. Pairing endpoints are rate-limited per IP.
- Session tokens go in the `Authorization: Bearer` header and expire after 30 days of inactivity. Only a SHA-256 hash is stored in `data/remote_paired_devices.json`.
- No CORS headers are sent. The web UI is same-origin with the bridge.
- Request bodies are capped at 10 MB.
- Revoke lost devices from the host page (`http://localhost:5678/host`). Run `python tests/test_security.py` after changes.
