# Test Notes - AMR Mic Fix v2 (Android APK)

## Overview
- **Branch:** `v1.4.0`
- **Component:** Android Mobile App (`android/`) & Web UI (`web/mobile_app.html`)
- **Target OS / Devices:** Samsung S24 (Android 14, API 34) and all modern Android devices (API 26+)
- **Version Code:** Bumped from `4` to `5` (`android:versionCode="5"`, `android:versionName="1.4.0"`)

---

## Changes Implemented

### 1. Direct Google Voice Dialog via `RecognizerIntent`
- In `MainActivity.java`:
  - Skipped headless background `SpeechRecognizer` entirely. Background speech services frequently fail on Android 14 / Samsung One UI due to background binding restrictions.
  - `startListening(lang)` checks `RECORD_AUDIO` permission, then directly invokes `launchSpeechDialog(lang)`.
  - `launchSpeechDialog(lang)` triggers `RecognizerIntent.ACTION_RECOGNIZE_SPEECH` via `startActivityForResult(intent, 103)` with:
    - `EXTRA_CALLING_PACKAGE = getPackageName()`
    - `EXTRA_LANGUAGE_MODEL = LANGUAGE_MODEL_FREE_FORM`
    - `EXTRA_LANGUAGE = lang` (default: `vi-VN`)
    - `EXTRA_PROMPT = "Nói với Antigravity..."`
  - In `onActivityResult`:
    - On `requestCode == 103`:
      - If `resultCode == RESULT_OK` and matches found: extracts top match and calls `sendSpeechResult(text)`.
      - If `RESULT_CANCELED` or no results: calls `sendSpeechStatus(false)`.
    - Always prefills input only, never auto-sends.
  - If `startActivityForResult` throws (e.g. no voice search app installed/enabled):
    - Shows native Toast: `"Cần bật Google Voice / Google app"`.
    - Calls `sendSpeechStatus(false)` and `sendSpeechEvent("onSpeechError", "not_supported")`.

### 2. Package Visibility Declarations (`AndroidManifest.xml`)
- Added `<action android:name="android.speech.action.RECOGNIZE_SPEECH" />` inside `<queries>`.
- Preserved `<action android:name="android.speech.RecognitionService" />` inside `<queries>`.
- Allows Android 11+ (API 30+) package visibility filtering to resolve voice search intents across packages.

### 3. Immediate Dialog Launch on Permission Grant
- In `onRequestPermissionsResult` (request code 102):
  - When `PERMISSION_GRANTED`, immediately calls `launchSpeechDialog(pendingSpeechLang)`.

### 4. Floating In-App Toast & Universal Error Handling (`mobile_app.html`)
- Replaced empty `showToast(title, summary)` stub with an animated, non-blocking floating dark toast banner:
  - Position: top-centered with auto-dismiss after 4 seconds and click-to-dismiss.
  - Escapes all HTML entities via `escapeHtml()`.
- Updated `window.onSpeechError(errorMsg)`:
  - Invokes `showToast(title, desc || errorMsg)` for **every single error condition**:
    - `permission_needed` / `permission_denied`
    - `network_error`
    - `not_supported`
    - `no_match`
    - Any unknown speech error code.
  - Eliminates modal `alert()` blocking on mobile WebViews.

---

## Verification & Test Results
- **Unit & Integration Tests:** 53 ran, 53 passed (1 skipped for missing environment on headless runner).
  - Security endpoints: Passed (session token isolation, rate limiting, token requirement, 401/403/413 checks).
  - Watchdog & Voice UI: Passed (`test_voice_recognized_text_is_never_auto_sent`, `test_no_broken_question_mark_encoding_patterns`, `test_watchdog_continue_only_prefills`).
  - Bridge & Routes: Passed (trailing slash normalization, auto-migration of legacy paired devices).
- **Compilation & Signing:**
  - Built locally using Android SDK 34 (`aapt2`, `javac`, `d8`, `zipalign`, `apksigner`).
  - Signed using official release keystore (`CN=Antigravity,OU=AI,O=VolumeVein,C=VN`).
  - Output binary: `android/Antigravity_Remote.apk` (52.79 KB).
