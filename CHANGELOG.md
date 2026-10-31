# Changelog

All notable changes to the `antigravity-mobile-remote` project are documented in this file.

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
