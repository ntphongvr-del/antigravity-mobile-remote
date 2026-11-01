package com.antigravity.remote;

import android.app.Activity;
import android.os.Bundle;
import android.os.Build;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebChromeClient;
import android.webkit.PermissionRequest;
import android.webkit.JavascriptInterface;
import android.content.Intent;
import android.net.Uri;
import android.view.KeyEvent;
import android.view.Window;
import android.view.WindowManager;
import android.content.SharedPreferences;
import android.content.ClipboardManager;
import android.content.ClipData;
import android.content.Context;
import android.widget.Toast;

public class MainActivity extends Activity {
    private WebView webView;
    private SharedPreferences prefs;
    private String currentServerBase = "";
    private android.speech.SpeechRecognizer speechRecognizer;
    private String pendingSpeechLang = "vi-VN";
    public static volatile boolean isAppInForeground = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);

        prefs = getSharedPreferences("antigravity_prefs", MODE_PRIVATE);

        // Request POST_NOTIFICATIONS permission on Android 13+ (API 33+)
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 101);
            }
        }

        startNotificationService();

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#03080a"));

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setMediaPlaybackRequiresUserGesture(false);

        webView.addJavascriptInterface(new AndroidBridge(), "AndroidBridge");

        // Keep all navigation within this WebView
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                if (url.startsWith("file://") || 
                    (currentServerBase.length() > 0 && url.startsWith(currentServerBase)) || 
                    url.startsWith("http://127.0.0.1") || 
                    url.startsWith("http://localhost")) {
                    return false;
                }
                try {
                    Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                    startActivity(intent);
                    return true;
                } catch (Exception e) {
                    return false;
                }
            }

            @Override
            public void onReceivedError(WebView view, int errorCode, String description, String failingUrl) {
                // If failed to load server URL, show reconnect fallback
                if (failingUrl != null && !failingUrl.startsWith("file://")) {
                    view.loadDataWithBaseURL(null, getErrorHtml(description, failingUrl), "text/html", "UTF-8", null);
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                MainActivity.this.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        request.grant(request.getResources());
                    }
                });
            }

            @Override
            public boolean onJsAlert(WebView view, String url, String message, final android.webkit.JsResult result) {
                new android.app.AlertDialog.Builder(MainActivity.this)
                    .setTitle("Antigravity")
                    .setMessage(message)
                    .setPositiveButton(android.R.string.ok, new android.content.DialogInterface.OnClickListener() {
                        public void onClick(android.content.DialogInterface dialog, int which) {
                            result.confirm();
                        }
                    })
                    .setCancelable(false)
                    .create()
                    .show();
                return true;
            }
        });

        setContentView(webView);

        String savedUrl = prefs.getString("server_url", null);
        if (savedUrl != null && savedUrl.trim().length() > 0) {
            connectToServer(savedUrl.trim());
        } else {
            showSetupScreen();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        isAppInForeground = true;
        if (prefs != null) prefs.edit().putBoolean("is_in_foreground", true).apply();
    }

    @Override
    protected void onPause() {
        super.onPause();
        isAppInForeground = false;
        if (prefs != null) prefs.edit().putBoolean("is_in_foreground", false).apply();
    }

    @Override
    protected void onDestroy() {
        isAppInForeground = false;
        if (prefs != null) prefs.edit().putBoolean("is_in_foreground", false).apply();
        if (speechRecognizer != null) {
            try { speechRecognizer.destroy(); } catch (Exception e) {}
            speechRecognizer = null;
        }
        super.onDestroy();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == 102) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                initAndStartSpeech(pendingSpeechLang);
            } else {
                Toast.makeText(this, "Cần cấp quyền Microphone để sử dụng giọng nói!", Toast.LENGTH_SHORT).show();
                sendSpeechEvent("onSpeechError", "permission_denied");
            }
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 103) {
            sendSpeechStatus(false);
            if (resultCode == RESULT_OK && data != null) {
                java.util.ArrayList<String> matches = data.getStringArrayListExtra(android.speech.RecognizerIntent.EXTRA_RESULTS);
                if (matches != null && !matches.isEmpty()) {
                    sendSpeechResult(matches.get(0));
                }
            }
        }
    }

    public void startListening(final String lang) {
        this.pendingSpeechLang = (lang != null && !lang.isEmpty()) ? lang : "vi-VN";
        if (Build.VERSION.SDK_INT >= 23) {
            if (checkSelfPermission("android.permission.RECORD_AUDIO") != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.RECORD_AUDIO"}, 102);
                return;
            }
        }
        initAndStartSpeech(pendingSpeechLang);
    }

    private void launchSpeechDialog(final String lang) {
        try {
            Intent intent = new Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(android.speech.RecognizerIntent.EXTRA_CALLING_PACKAGE, getPackageName());
            intent.putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE, lang);
            intent.putExtra(android.speech.RecognizerIntent.EXTRA_PROMPT, "Nói với Antigravity...");
            startActivityForResult(intent, 103);
            sendSpeechStatus(true);
        } catch (Exception ex) {
            sendSpeechStatus(false);
            sendSpeechEvent("onSpeechError", "not_supported");
            Toast.makeText(this, "Thiết bị chưa cài đặt hoặc bật Google Voice!", Toast.LENGTH_LONG).show();
        }
    }

    private void initAndStartSpeech(final String lang) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    if (speechRecognizer != null) {
                        try { speechRecognizer.destroy(); } catch (Exception ignored) {}
                        speechRecognizer = null;
                    }
                    if (!android.speech.SpeechRecognizer.isRecognitionAvailable(MainActivity.this)) {
                        launchSpeechDialog(lang);
                        return;
                    }
                    speechRecognizer = android.speech.SpeechRecognizer.createSpeechRecognizer(MainActivity.this);
                    if (speechRecognizer == null) {
                        launchSpeechDialog(lang);
                        return;
                    }
                    speechRecognizer.setRecognitionListener(new android.speech.RecognitionListener() {
                        @Override
                        public void onReadyForSpeech(Bundle params) {
                            sendSpeechStatus(true);
                        }
                        @Override
                        public void onBeginningOfSpeech() {}
                        @Override
                        public void onRmsChanged(float rmsdB) {}
                        @Override
                        public void onBufferReceived(byte[] buffer) {}
                        @Override
                        public void onEndOfSpeech() {
                            sendSpeechStatus(false);
                        }
                        @Override
                        public void onError(int error) {
                            sendSpeechStatus(false);
                            if (error == android.speech.SpeechRecognizer.ERROR_CLIENT || error == android.speech.SpeechRecognizer.ERROR_SERVER) {
                                launchSpeechDialog(lang);
                                return;
                            }
                            String msg = "speech_error_" + error;
                            if (error == android.speech.SpeechRecognizer.ERROR_NETWORK || error == android.speech.SpeechRecognizer.ERROR_NETWORK_TIMEOUT) {
                                msg = "network_error";
                            } else if (error == android.speech.SpeechRecognizer.ERROR_NO_MATCH) {
                                msg = "no_match";
                            } else if (error == android.speech.SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                                msg = "permission_needed";
                            }
                            sendSpeechEvent("onSpeechError", msg);
                        }
                        @Override
                        public void onResults(Bundle results) {
                            sendSpeechStatus(false);
                            if (results != null) {
                                java.util.ArrayList<String> matches = results.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION);
                                if (matches != null && !matches.isEmpty()) {
                                    sendSpeechResult(matches.get(0));
                                }
                            }
                        }
                        @Override
                        public void onPartialResults(Bundle partialResults) {}
                        @Override
                        public void onEvent(int eventType, Bundle params) {}
                    });

                    Intent intent = new Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                    intent.putExtra(android.speech.RecognizerIntent.EXTRA_CALLING_PACKAGE, getPackageName());
                    intent.putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                    intent.putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE, lang);
                    intent.putExtra(android.speech.RecognizerIntent.EXTRA_PARTIAL_RESULTS, false);
                    speechRecognizer.startListening(intent);
                } catch (Exception e) {
                    launchSpeechDialog(lang);
                }
            }
        });
    }

    public void stopListening() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (speechRecognizer != null) {
                    try { speechRecognizer.stopListening(); } catch (Exception e) {}
                }
                sendSpeechStatus(false);
            }
        });
    }

    private void sendSpeechStatus(final boolean listening) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView != null) {
                    webView.evaluateJavascript("if (window.onSpeechListening) { window.onSpeechListening(" + listening + "); }", null);
                }
            }
        });
    }

    private void sendSpeechResult(final String text) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView != null && text != null) {
                    String safeJson = org.json.JSONObject.quote(text);
                    webView.evaluateJavascript("if (window.onSpeechResult) { window.onSpeechResult(" + safeJson + "); }", null);
                }
            }
        });
    }

    private void sendSpeechEvent(final String funcName, final String message) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView != null) {
                    String safeMsg = message != null ? org.json.JSONObject.quote(message) : "''";
                    webView.evaluateJavascript("if (window." + funcName + ") { window." + funcName + "(" + safeMsg + "); }", null);
                }
            }
        });
    }

    private void showSetupScreen() {
        currentServerBase = "";
        webView.loadDataWithBaseURL("https://local.setup/", getSetupHtml(), "text/html", "UTF-8", null);
    }

    private void connectToServer(String targetUrl) {
        if (targetUrl == null) targetUrl = "";
        targetUrl = targetUrl.trim();

        if (targetUrl.isEmpty()) {
            Toast.makeText(this, "Vui lòng nhập link hoặc mã kết nối!", Toast.LENGTH_SHORT).show();
            return;
        }

        if (targetUrl.contains("@") && !targetUrl.startsWith("http://") && !targetUrl.startsWith("https://")) {
            Toast.makeText(this, "Đây là ô nhập link PC (ví dụ: https://anti.volumevein.com), chưa phải ô điền email!", Toast.LENGTH_LONG).show();
            return;
        }

        if (!targetUrl.startsWith("http://") && !targetUrl.startsWith("https://")) {
            targetUrl = "https://" + targetUrl;
        }

        while (targetUrl.endsWith("/")) {
            targetUrl = targetUrl.substring(0, targetUrl.length() - 1);
        }

        if (!targetUrl.endsWith("/remote")) {
            targetUrl = targetUrl + "/remote";
        }

        // Extract base host for navigation allowlist
        try {
            Uri parsed = Uri.parse(targetUrl);
            currentServerBase = parsed.getScheme() + "://" + parsed.getHost();
        } catch (Exception e) {
            currentServerBase = targetUrl;
        }

        prefs.edit().putString("server_url", targetUrl).apply();
        Toast.makeText(this, "Đang kết nối tới PC...", Toast.LENGTH_SHORT).show();
        startNotificationService();
        webView.loadUrl(targetUrl);
    }

    private void startNotificationService() {
        try {
            Intent svc = new Intent(this, AgentNotificationService.class);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svc);
            } else {
                startService(svc);
            }
        } catch (Exception e) {}
    }

    public class AndroidBridge {
        @JavascriptInterface
        public void setSessionAuth(final String serverUrl, final String token) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    prefs.edit()
                        .putString("server_url", serverUrl)
                        .putString("session_token", token)
                        .apply();
                    startNotificationService();
                }
            });
        }

        @JavascriptInterface
        public void toggleNotifications(final boolean enable) {
            prefs.edit().putBoolean("bg_notifications_enabled", enable).apply();
        }

        @JavascriptInterface
        public boolean isNotificationEnabled() {
            return prefs.getBoolean("bg_notifications_enabled", true);
        }

        @JavascriptInterface
        public void saveAndConnect(final String input) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    connectToServer(input);
                }
            });
        }

        @JavascriptInterface
        public void resetConnection() {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    prefs.edit().remove("server_url").apply();
                    Toast.makeText(MainActivity.this, "Đã ngắt kết nối. Bạn có thể kết nối với PC khác.", Toast.LENGTH_SHORT).show();
                    showSetupScreen();
                }
            });
        }

        @JavascriptInterface
        public void startVoiceInput(final String lang) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.startListening(lang);
                }
            });
        }

        @JavascriptInterface
        public void stopVoiceInput() {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.stopListening();
                }
            });
        }

        @JavascriptInterface
        public boolean isVoiceAvailable() {
            return android.speech.SpeechRecognizer.isRecognitionAvailable(MainActivity.this);
        }

        @JavascriptInterface
        public void syncWatchdogSettings(final String settingsJson) {
            if (settingsJson == null) return;
            try {
                org.json.JSONObject obj = new org.json.JSONObject(settingsJson);
                SharedPreferences.Editor editor = prefs.edit();
                editor.putString("watchdog_settings", settingsJson);
                if (obj.has("enabled")) editor.putBoolean("watchdog_master_enabled", obj.optBoolean("enabled", true));
                if (obj.has("popup_enabled")) editor.putBoolean("watchdog_popup_enabled", obj.optBoolean("popup_enabled", true));
                if (obj.has("bark_enabled")) editor.putBoolean("watchdog_bark_enabled", obj.optBoolean("bark_enabled", false));
                if (obj.has("vibration_enabled")) editor.putBoolean("watchdog_vibration_enabled", obj.optBoolean("vibration_enabled", true));
                if (obj.has("notifications_enabled")) editor.putBoolean("watchdog_notifications_enabled", obj.optBoolean("notifications_enabled", true));
                
                org.json.JSONObject types = obj.optJSONObject("alert_types");
                if (types != null) {
                    editor.putBoolean("watchdog_type_cancelled", types.optBoolean("cancelled", true));
                    editor.putBoolean("watchdog_type_stalled", types.optBoolean("stalled", true));
                    editor.putBoolean("watchdog_type_loop", types.optBoolean("loop", true));
                    editor.putBoolean("watchdog_type_waiting", types.optBoolean("waiting", true));
                }
                editor.apply();
            } catch (Exception e) {}
        }

        @JavascriptInterface
        public String getClipboard() {
            try {
                ClipboardManager clipboard = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                if (clipboard != null && clipboard.hasPrimaryClip() && clipboard.getPrimaryClip().getItemCount() > 0) {
                    CharSequence text = clipboard.getPrimaryClip().getItemAt(0).getText();
                    return text != null ? text.toString() : "";
                }
            } catch (Exception e) {}
            return "";
        }
    }

    private String getSetupHtml() {
        return "<!DOCTYPE html>" +
        "<html lang='vi'>" +
        "<head>" +
        "<meta charset='utf-8'>" +
        "<meta name='viewport' content='width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no'>" +
        "<title>Antigravity Mobile</title>" +
        "<style>" +
        "  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }" +
        "  body { background: #03080a; color: #ffffff; min-height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 24px 20px; }" +
        "  .glow-bg { position: fixed; width: 280px; height: 280px; border-radius: 50%; background: radial-gradient(circle, rgba(200, 255, 0, 0.12) 0%, transparent 70%); top: 15%; pointer-events: none; z-index: 0; }" +
        "  .card { position: relative; z-index: 1; width: 100%; max-width: 420px; background: rgba(10, 20, 24, 0.85); border: 1px solid rgba(200, 255, 0, 0.25); border-radius: 24px; padding: 32px 24px; box-shadow: 0 16px 40px rgba(0,0,0,0.6); backdrop-filter: blur(16px); text-align: center; }" +
        "  .logo-icon { width: 56px; height: 56px; border-radius: 50%; background: #03080a; border: 3px solid #c8ff00; margin: 0 auto 16px; display: flex; align-items: center; justify-content: center; box-shadow: 0 0 20px rgba(200, 255, 0, 0.35); }" +
        "  .logo-dot { width: 20px; height: 20px; border-radius: 50%; background: #c8ff00; }" +
        "  h1 { font-size: 22px; font-weight: 700; letter-spacing: -0.3px; color: #ffffff; margin-bottom: 6px; }" +
        "  p.sub { font-size: 13px; color: #8ba2ab; margin-bottom: 24px; line-height: 1.4; }" +
        "  .input-label { display: block; text-align: left; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.8px; color: #c8ff00; margin-bottom: 8px; }" +
        "  .input-wrapper { position: relative; margin-bottom: 14px; }" +
        "  input[type='text'] { width: 100%; height: 52px; background: rgba(3, 8, 10, 0.9); border: 1.5px solid rgba(200, 255, 0, 0.35); border-radius: 14px; color: #ffffff; font-size: 14px; padding: 0 16px; outline: none; transition: border 0.2s, box-shadow 0.2s; }" +
        "  input[type='text']:focus { border-color: #c8ff00; box-shadow: 0 0 12px rgba(200, 255, 0, 0.25); }" +
        "  input::placeholder { color: #4c626d; font-size: 12px; }" +
        "  .btn-row { display: flex; gap: 8px; margin-bottom: 20px; }" +
        "  .btn-paste { flex: 1; height: 42px; background: rgba(255, 255, 255, 0.06); border: 1px solid rgba(255, 255, 255, 0.15); border-radius: 12px; color: #d0e0e5; font-size: 13px; font-weight: 600; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 6px; }" +
        "  .btn-connect { width: 100%; height: 52px; background: #c8ff00; border: none; border-radius: 14px; color: #03080a; font-size: 15px; font-weight: 700; letter-spacing: 0.5px; cursor: pointer; box-shadow: 0 4px 18px rgba(200, 255, 0, 0.4); display: flex; align-items: center; justify-content: center; gap: 8px; margin-bottom: 24px; transition: transform 0.1s; }" +
        "  .btn-connect:active { transform: scale(0.98); }" +
        "  .guide-box { background: rgba(3, 8, 10, 0.6); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 16px; padding: 16px; text-align: left; font-size: 12px; line-height: 1.6; color: #9bb3bc; }" +
        "  .guide-title { font-weight: 700; color: #ffffff; margin-bottom: 8px; display: flex; align-items: center; gap: 6px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }" +
        "  .guide-step { margin-bottom: 6px; display: flex; gap: 8px; }" +
        "  .step-num { color: #c8ff00; font-weight: 700; }" +
        "</style>" +
        "</head>" +
        "<body>" +
        "  <div class='glow-bg'></div>" +
        "  <div class='card'>" +
        "    <div class='logo-icon'><div class='logo-dot'></div></div>" +
        "    <h1>Antigravity Mobile</h1>" +
        "    <p class='sub'>Đồng bộ trực tiếp với Antigravity PC của bạn</p>" +
        "    <label class='input-label'>Mã hoặc Link kết nối từ PC</label>" +
        "    <div class='input-wrapper'>" +
        "      <input type='text' id='codeUrlInput' placeholder='https://anti.volumevein.com' spellcheck='false' autocomplete='off'>" +
        "    </div>" +
        "    <div class='btn-row'>" +
        "      <button type='button' class='btn-paste' onclick='doPaste()'>📋 Dán từ bộ nhớ tạm</button>" +
        "    </div>" +
        "    <button type='button' class='btn-connect' onclick='doConnect()'>⚡ KẾT NỐI VÀ ĐỒNG BỘ</button>" +
        "    <div class='guide-box'>" +
        "      <div class='guide-title'>💡 Cách lấy mã trên PC của bạn:</div>" +
        "      <div class='guide-step'><span class='step-num'>1.</span><span>Mở thư mục <b>Antigravity_Mobile_Bridge</b> trên máy tính của bạn.</span></div>" +
        "      <div class='guide-step'><span class='step-num'>2.</span><span>Bấm chạy file <b>Chay_Ket_Noi.bat</b>.</span></div>" +
        "      <div class='guide-step'><span class='step-num'>3.</span><span>Copy <b>Link kết nối</b> hiện trên màn hình máy tính và dán vào đây.</span></div>" +
        "    </div>" +
        "  </div>" +
        "  <script>" +
        "    function doPaste() {" +
        "      try {" +
        "        if (window.AndroidBridge && window.AndroidBridge.getClipboard) {" +
        "          var clip = window.AndroidBridge.getClipboard();" +
        "          if (clip && clip.trim().length > 0) {" +
        "            document.getElementById('codeUrlInput').value = clip.trim();" +
        "            return;" +
        "          }" +
        "        }" +
        "        if (navigator.clipboard && navigator.clipboard.readText) {" +
        "          navigator.clipboard.readText().then(function(t) {" +
        "            if (t) document.getElementById('codeUrlInput').value = t.trim();" +
        "          }).catch(function(){});" +
        "        }" +
        "      } catch(e) {}" +
        "    }" +
        "    function doConnect() {" +
        "      var val = document.getElementById('codeUrlInput').value;" +
        "      if (!val || val.trim().length === 0) {" +
        "        alert('Vui lòng nhập hoặc dán đường link kết nối từ PC của bạn!');" +
        "        return;" +
        "      }" +
        "      if (window.AndroidBridge && window.AndroidBridge.saveAndConnect) {" +
        "        window.AndroidBridge.saveAndConnect(val.trim());" +
        "      }" +
        "    }" +
        "  </script>" +
        "</body>" +
        "</html>";
    }

    private String getErrorHtml(String desc, String failedUrl) {
        return "<!DOCTYPE html>" +
        "<html lang='vi'>" +
        "<head>" +
        "<meta charset='utf-8'>" +
        "<meta name='viewport' content='width=device-width, initial-scale=1.0'>" +
        "<style>" +
        "  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }" +
        "  body { background: #03080a; color: #ffffff; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px; text-align: center; }" +
        "  .card { width: 100%; max-width: 380px; background: rgba(15, 23, 28, 0.9); border: 1px solid rgba(255, 80, 80, 0.3); border-radius: 20px; padding: 28px 20px; }" +
        "  h2 { color: #ff6b6b; font-size: 18px; margin-bottom: 12px; }" +
        "  p { font-size: 13px; color: #8ba2ab; line-height: 1.5; margin-bottom: 20px; }" +
        "  .btn { width: 100%; height: 46px; border-radius: 12px; font-size: 14px; font-weight: 600; cursor: pointer; border: none; margin-bottom: 10px; }" +
        "  .btn-retry { background: #c8ff00; color: #03080a; }" +
        "  .btn-reset { background: rgba(255,255,255,0.08); color: #d0e0e5; border: 1px solid rgba(255,255,255,0.15); }" +
        "</style>" +
        "</head>" +
        "<body>" +
        "  <div class='card'>" +
        "    <h2>⚠️ Không thể kết nối tới PC</h2>" +
        "    <p>Hãy đảm bảo máy tính PC của bạn đang bật và file <b>Chay_Ket_Noi.bat</b> đang chạy trên máy tính đó.</p>" +
        "    <button class='btn btn-retry' onclick='location.reload()'>🔄 Thử kết nối lại</button>" +
        "    <button class='btn btn-reset' onclick='if(window.AndroidBridge) window.AndroidBridge.resetConnection();'>⚙️ Đổi mã kết nối khác</button>" +
        "  </div>" +
        "</body>" +
        "</html>";
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && webView.canGoBack()) {
            webView.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }
}
