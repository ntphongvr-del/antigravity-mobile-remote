# Changelog

All notable changes to the `antigravity-mobile-remote` project are documented in this file.

## [1.4.0] - 2026-11-01

### Added
- **Voice Commands (Speech-to-Text)**:
  - Microphone button integrated in chat input bar with active pulse animation.
  - Web Speech API support for PWA / desktop web browsers.
  - Native `SpeechRecognizer` integration for Android WebView via `AndroidBridge` with runtime `RECORD_AUDIO` permission handling on first tap.
  - Language selection: Vietnamese (`vi-VN`, default) and English (`en-US`), persisted in `localStorage`.
  - Safety guarantee: Recognized voice text is **prefilled only** into the input box; never sent automatically.
- **Robo-Dog Watchdog (Passive Sentinel)**:
  - Background detection of four critical agent execution conditions:
    1. `cancelled`: Agent execution was cancelled by user.
    2. `stalled`: Agent is running but produced no new step for > 5 minutes.
    3. `loop`: Same tool call or output repeated 3 times within 10 steps.
    4. `waiting`: Approval or user interaction pending for > 2 minutes.
  - Debounce: Maximum 1 alert per type per 10 minutes; automatically clears when resolved.
  - Snooze: 30-minute silence function (`POST /api/remote/watchdog/snooze`).
  - Interactive mascot popup card with quick actions:
    - "Ti?p t?c" (`Continue`): Prefills `"continue"` into chat input (never sends).
    - "D?ng" (`Stop`): Calls Cascade cancellation with user confirmation.
    - "T?m d?ng 30p" (`Snooze`): Snoozes watchdog alerts for 30 minutes.
  - Safety guarantee: Watchdog alerts only; never executes commands, approves, or sends messages autonomously.
  - Audio & tactile alerts: Web Audio API synth double-bark and device vibration (`navigator.vibrate`).
  - Low-priority Android background notification channel (`Watchdog`), suppressed while app is in foreground.
- **Settings & Preferences Management**:
  - Left drawer menu ("DANH M?C") settings group directly under background notifications switch.
  - Master toggle ("Ch? robot canh agent") and compact sub-switches: Popup, Bark sound, Vibration, System notifications.
  - Expandable "Lo?i c?nh b?o" group: B? h?y, ??ng im, L?p l?nh, Ch? duy?t.
  - Full bidirectional persistence between `localStorage`, Android `SharedPreferences`, and PC bridge API.

### Added
- **One-Click Windows Portable Executable (`AntigravityRemote.exe`)**:
  - Packaged bridge as a standalone single-file binary with PyInstaller (`--onefile`, embedded `web/` assets and `Antigravity_Remote.apk`, desktop icon). No Python installation required for end users.
  - Automatic download and SHA-256 verification of official `cloudflared.exe` release binary into `%LOCALAPPDATA%\AntigravityRemote\`.
  - App state and databases isolated in `%LOCALAPPDATA%\AntigravityRemote\data` instead of next to the executable.
  - "Antigravity not detected, open Antigravity IDE first" warning printed in terminal and displayed as a live banner in Host Manager when language server is inactive.
  - Optional "Start with Windows" toggle in Host Manager (`/host`) creating a user Startup shortcut (disabled by default; strictly loopback-only).
- **Automated CI & Release Workflows (GitHub Actions)**:
  - `.github/workflows/test.yml`: Cross-platform unit & integration test runner on every push/PR (`ubuntu-latest` and `windows-latest`).
  - `.github/workflows/release.yml`: Automatic build of `AntigravityRemote.exe` and `Antigravity_Remote.apk` upon `v*` tag push, signing APK via GitHub Secrets (`AMR_KEYSTORE_BASE64`, `AMR_KEYSTORE_PASSWORD`), generating `SHA256SUMS.txt`, and publishing release marked as Latest.
  - Stopped committing prebuilt APK binaries into git; served on-demand from bundled copy via `/download/apk`.
- **Documentation**:
  - Full English `README.md` and Vietnamese `README.vi.md` with 3-step quick start, requirements, FAQ, troubleshooting, security notes, and source build instructions.
- **Unit & Integration Test Suite (`tests/test_v140.py`)**:
  - Verification that tampered `cloudflared.exe` is rejected by SHA-256 checksum check.
  - Verification that data directory resolves under `%LOCALAPPDATA%\AntigravityRemote\data`.
  - Verification that startup toggle endpoints (`/api/host/startup`) strictly reject remote / non-local callers with 403 Forbidden.

### Changed
- Default `AMR_SEARCH_ROOTS` changed to repository folder only, removing scan of user profile roots.
- Removed `test_results.txt` from repository tracking and added to `.gitignore`.

## [1.3.0] - 2026-10-31

### Added
- **Background Agent State Watcher (`bridge/agent_watcher.py`)**:
  - Live trajectory monitoring tracking `running`, `waiting_approval`, `done`, and `error` states across active conversations via transcript tailing.
  - Event queue with condition variable supporting long-polling up to 25s (`GET /api/remote/events?since=<event_id>`).
  - Pending approvals store tracking pending user decisions with command / diff preview (`GET /api/remote/pending`).
  - Remote decision dispatching (`POST /api/remote/pending/{id}/approve` and `/reject`). Stale steps return `409 Conflict`.
  - Remote Cascade cancellation (`POST /api/remote/agent/stop`) forwarding to Connect-RPC `/exa.language_server_pb.LanguageServerService/CancelCascadeInvocation`.
  - Destructive command regex detector (`rm`, `del`, `format`, `git push --force`, `git reset --hard`, `drop table`, `drop database`).
  - Dispatched commands auditing logged into `data/remote_dispatched_commands.json` with timestamp and device ID.
- **Android Background Notification Service (`android/src/.../AgentNotificationService.java`)**:
  - Native lightweight foreground service long-polling `/api/remote/events`.
  - High-priority notifications on the "Agent" channel with actionable `Approve` and `Reject` buttons.
  - Guardrail: Destructive commands require opening the app to confirm, preventing accidental single-tap execution.
  - Android 13+ `POST_NOTIFICATIONS` runtime permission handling.
  - Background notification toggle integrated into UI and AndroidBridge.
  - Tiny native footprint: 48.79 KB signed release APK (zero Firebase).
- **Enhanced Mobile Web UI (`web/mobile_app.html`)**:
  - "Pending" tab displaying pending approval cards with full command/diff preview.
  - Interactive confirmation dialog for destructive actions.
  - Status dots in the conversation drawer (`running`, `waiting_approval`, `done`, `error`).
  - Real-time Stop button on active running conversations.
  - In-page notification toast banners and browser title alerts for PWA.
- **RPC Notes Documentation (`docs/RPC_NOTES.md`)**:
  - Detailed findings of verified local Antigravity Connect-RPC methods vs file-based transcript fallbacks.

### Security
- All v1.2.1 security guarantees preserved (loopback isolation, SHA-256 tokens, per-IP rate limiting, 10MB payload limit).
- All command, summary, and diff text strictly escaped to prevent XSS.
- All approval, reject, and stop actions require valid Bearer token authorization.
