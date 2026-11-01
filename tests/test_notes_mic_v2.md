# Test Notes - AMR v1.4.0: Voice Input Architecture

## Overview
- **Branch:** `v1.4.0`
- **Component:** Android Mobile App (`android/`) & Web UI (`web/mobile_app.html`)
- **Version Code:** `6` (`android:versionCode="6"`, `android:versionName="1.4.0"`)
- **Key Decision:** Voice input: use the keyboard mic (Samsung Keyboard / Gboard / native IME voice typing).

---

## Rationale
Modern Android mobile devices (e.g. Samsung Galaxy S24 running Android 14) provide highly accurate, system-integrated voice-to-text dictation directly on the virtual keyboard (Samsung Voice Input, Gboard Voice Typing). 
In-app speech recognition implementations via WebView/headless `SpeechRecognizer` encounter severe OS-level background service binding restrictions, package visibility blocks, and conflicting audio focus policies across OEMs.

By leveraging the native keyboard's built-in mic:
1. **Zero Permission Overhead:** The app no longer requires `android.permission.RECORD_AUDIO`, significantly improving user privacy and avoiding Play Protect runtime permission friction.
2. **Universal Compatibility:** Works seamlessly across all Android OEM keyboards (Samsung, Google Gboard, SwiftKey, Xiaomi) and browser clients without any custom service bridging.
3. **Clean UI & Input Flow:** Removed redundant in-app mic button and language picker. Chat input bar retains a clean layout (`input` + `send` button). Voice dictation directly fills the text box where the user can review and edit before sending.

---

## Changes Implemented

### 1. `mobile_app.html`
- Removed `.btn-mic`, `.btn-mic.listening`, `@keyframes micPulse`, `.voice-lang-select` styles.
- Removed in-app microphone button (`#btnMic`) from the chat input bar.
- Removed voice input language selector (`#selectVoiceLang`) from the drawer settings menu.
- Removed all in-app voice JS state and methods:
  - `isVoiceListening`, `webSpeechRecognizer`
  - `startVoiceInput()`, `stopVoiceInput()`, `toggleVoiceInput()`, `setMicListening()`
  - `getSelectedVoiceLang()`, `onVoiceLangChanged()`
  - `window.onSpeechListening`, `window.onSpeechResult`, `window.onSpeechError`
- Kept `showToast()` floating notification banner for watchdog and user interaction alerts.

### 2. `MainActivity.java`
- Removed all speech recognition imports and fields (`pendingSpeechLang`).
- Removed `startListening`, `launchSpeechDialog`, and `stopListening`.
- Removed `onActivityResult` (request code 103) and `onRequestPermissionsResult` (request code 102).
- Removed JavascriptInterface bridge methods: `startVoiceInput()`, `stopVoiceInput()`, and `isVoiceAvailable()`.

### 3. `AndroidManifest.xml`
- Bumped `android:versionCode` to `6`.
- Removed `<uses-permission android:name="android.permission.RECORD_AUDIO" />`.
- Removed `<queries>` block entirely (no package queries required).

### 4. `CHANGELOG.md`
- Updated v1.4.0 notes to reflect: "Voice input: use the keyboard mic".

---

## Verification & Test Results
- **Unit & Integration Test Suite (`tests/test_*.py`):** 53 tests ran, 53 passed (1 skipped for missing environment on headless runner).
- **Clean Input Bar Verified:** `test_voice_input_uses_keyboard_mic_and_clean_input_bar` confirms removal of in-app mic button and presence of clean input + send layout.
- **Signed Binary Built:** `android/Antigravity_Remote.apk` built and signed with release keystore.
