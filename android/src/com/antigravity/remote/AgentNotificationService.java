package com.antigravity.remote;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Build;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.regex.Pattern;

public class AgentNotificationService extends Service {
    public static final String CHANNEL_ID = "Agent_v2";
    public static final String CHANNEL_NAME = "Agent Notifications";
    public static final String WATCHDOG_CHANNEL_ID = "Watchdog_v2";
    public static final String ACTION_APPROVE = "com.antigravity.remote.ACTION_APPROVE";
    public static final String ACTION_REJECT = "com.antigravity.remote.ACTION_REJECT";
    public static final String EXTRA_PENDING_ID = "pending_id";

    private static final Pattern DESTRUCTIVE_REGEX = Pattern.compile(
        "\\b(Remove-Item|rmdir|rd\\s+.*[/\\\\]s|del|rm\\s+|format\\s+|git\\s+clean\\s+.*-f|git\\s+push\\s+.*--force|git\\s+reset\\s+--hard|mkfs|shutdown|chmod\\s+.*-[a-zA-Z]*R|chown\\s+.*-[a-zA-Z]*R|(curl|wget)\\s+.*\\|\\s*(ba|z)?sh|drop\\s+table|drop\\s+database)\\b",
        Pattern.CASE_INSENSITIVE
    );

    private boolean isRunning = false;
    private Thread pollingThread;
    private String lastEventId = "";

    @Override
    public void onCreate() {
        super.onCreate();
        createNotificationChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null) {
            String action = intent.getAction();
            if (ACTION_APPROVE.equals(action)) {
                final String pid = intent.getStringExtra(EXTRA_PENDING_ID);
                handleActionAsync(pid, true);
                dismissNotification(intent.getIntExtra("notif_id", 0));
                return START_STICKY;
            } else if (ACTION_REJECT.equals(action)) {
                final String pid = intent.getStringExtra(EXTRA_PENDING_ID);
                handleActionAsync(pid, false);
                dismissNotification(intent.getIntExtra("notif_id", 0));
                return START_STICKY;
            }
        }

        startForeground(1001, createRunningNotification());

        if (!isRunning) {
            isRunning = true;
            pollingThread = new Thread(new Runnable() {
                @Override
                public void run() {
                    pollEventsLoop();
                }
            });
            pollingThread.start();
        }

        return START_STICKY;
    }

    private void dismissNotification(int id) {
        if (id > 0) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.cancel(id);
        }
    }

    private void handleActionAsync(final String pendingId, final boolean approve) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                SharedPreferences prefs = getSharedPreferences("antigravity_prefs", Context.MODE_PRIVATE);
                String serverUrl = prefs.getString("server_url", "");
                String token = prefs.getString("session_token", "");
                if (serverUrl.isEmpty() || token.isEmpty() || pendingId == null) return;

                String endpoint = serverUrl.replaceAll("/+$", "") + "/api/remote/pending/" + pendingId + "/" + (approve ? "approve" : "reject");
                try {
                    URL u = new URL(endpoint);
                    HttpURLConnection conn = (HttpURLConnection) u.openConnection();
                    conn.setRequestMethod("POST");
                    conn.setRequestProperty("Content-Type", "application/json");
                    conn.setRequestProperty("Authorization", "Bearer " + token);
                    conn.setDoOutput(true);
                    OutputStream os = conn.getOutputStream();
                    os.write("{}".getBytes("UTF-8"));
                    os.close();
                    conn.getResponseCode();
                    conn.disconnect();
                } catch (Exception e) {}
            }
        }).start();
    }

    private void pollEventsLoop() {
        while (isRunning) {
            SharedPreferences prefs = getSharedPreferences("antigravity_prefs", Context.MODE_PRIVATE);
            boolean enabled = prefs.getBoolean("bg_notifications_enabled", true);
            if (!enabled) {
                try { Thread.sleep(5000); } catch (Exception e) {}
                continue;
            }

            String serverUrl = prefs.getString("server_url", "");
            String token = prefs.getString("session_token", "");
            if (serverUrl.isEmpty() || token.isEmpty()) {
                try { Thread.sleep(4000); } catch (Exception e) {}
                continue;
            }

            try {
                String fullUrl = serverUrl.replaceAll("/+$", "") + "/api/remote/events/?since=" + lastEventId + "&timeout=25";
                URL u = new URL(fullUrl);
                HttpURLConnection conn = (HttpURLConnection) u.openConnection();
                conn.setRequestMethod("GET");
                conn.setRequestProperty("Authorization", "Bearer " + token);
                conn.setConnectTimeout(10000);
                conn.setReadTimeout(30000);

                int code = conn.getResponseCode();
                if (code == 200) {
                    BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), "UTF-8"));
                    StringBuilder sb = new StringBuilder();
                    String line;
                    while ((line = br.readLine()) != null) sb.append(line);
                    br.close();

                    JSONObject root = new JSONObject(sb.toString());
                    if (root.optBoolean("success", false)) {
                        JSONArray events = root.optJSONArray("events");
                        if (events != null) {
                            for (int i = 0; i < events.length(); i++) {
                                JSONObject ev = events.getJSONObject(i);
                                lastEventId = ev.optString("event_id", lastEventId);
                                postAgentNotification(ev);
                            }
                        }
                    }
                } else if (code == 401) {
                    // Session expired
                    Thread.sleep(10000);
                } else {
                    Thread.sleep(3000);
                }
                conn.disconnect();
            } catch (Exception e) {
                try { Thread.sleep(4000); } catch (Exception ex) {}
            }
        }
    }

    private void postAgentNotification(JSONObject ev) {
        SharedPreferences prefs = getSharedPreferences("antigravity_prefs", Context.MODE_PRIVATE);
        boolean inForeground = prefs.getBoolean("is_in_foreground", false) || MainActivity.isAppInForeground;
        if (inForeground) {
            // Suppress all notifications while app is in foreground
            return;
        }

        String type = ev.optString("type", "done");
        if ("watchdog_alert".equals(type)) {
            boolean master = prefs.getBoolean("watchdog_master_enabled", true);
            boolean notifs = prefs.getBoolean("watchdog_notifications_enabled", true);
            if (!master || !notifs) {
                return;
            }
            boolean master = prefs.getBoolean("watchdog_master_enabled", true);
            boolean notifs = prefs.getBoolean("watchdog_notifications_enabled", true);
            if (!master || !notifs) {
                return;
            }
            String alertType = ev.optString("alert_type", "");
            if (alertType.isEmpty()) {
                alertType = ev.optString("command", "");
            }
            if (!alertType.isEmpty()) {
                boolean typeEnabled = prefs.getBoolean("watchdog_type_" + alertType, true);
                if (!typeEnabled) return;
            }

            int notifId = (int) System.currentTimeMillis();
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;

            Intent openIntent = new Intent(this, MainActivity.class);
            openIntent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pOpen = PendingIntent.getActivity(this, notifId, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

            Notification.Builder b;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                b = new Notification.Builder(this, WATCHDOG_CHANNEL_ID);
            } else {
                b = new Notification.Builder(this);
            }

            String dogTitle = ev.optString("title", "Cảnh báo Chó Robot");
            String dogSummary = ev.optString("summary", "Robo-dog phát hiện agent cần chú ý");
            b.setContentTitle(dogTitle)
             .setContentText(dogSummary)
             .setSmallIcon(R.mipmap.ic_launcher)
             .setContentIntent(pOpen)
             .setPriority(Notification.PRIORITY_LOW)
             .setAutoCancel(true);

            nm.notify(notifId, b.build());
            if (prefs.getBoolean("watchdog_vibration_enabled", true)) {
                vibrateOnce();
            }
            return;
        }
        String title = ev.optString("title", "Antigravity Agent");
        String summary = ev.optString("summary", "");
        String actionCmd = ev.optString("command", "");
        if (actionCmd.isEmpty()) {
            actionCmd = ev.optString("pending_action", "");
        }
        boolean isDestructive = ev.optBoolean("is_destructive", false) || DESTRUCTIVE_REGEX.matcher(actionCmd).find();

        int notifId = (int) System.currentTimeMillis();
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;

        Intent openIntent = new Intent(this, MainActivity.class);
        openIntent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pOpen = PendingIntent.getActivity(this, notifId, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            b = new Notification.Builder(this, CHANNEL_ID);
        } else {
            b = new Notification.Builder(this);
        }

        b.setContentTitle(title)
         .setContentText(summary.isEmpty() ? actionCmd : summary)
         .setSmallIcon(R.mipmap.ic_launcher)
         .setContentIntent(pOpen)
         .setAutoCancel(true);

        b.setPriority(Notification.PRIORITY_LOW);
        if ("approval_needed".equals(type)) {
            vibrateOnce();
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                b.setCategory(Notification.CATEGORY_STATUS);
            }

            if (!actionCmd.isEmpty()) {
                b.setStyle(new Notification.BigTextStyle().bigText("LỆNH YÊU CẦU DUYỆT:\n" + actionCmd));
            }

            // Destructive commands REQUIRE opening app, never 1-tap approve
            if (!isDestructive) {
                String pendingId = ev.optString("pending_id", "");
                if (!pendingId.isEmpty()) {
                    Intent appIntent = new Intent(this, AgentNotificationService.class);
                    appIntent.setAction(ACTION_APPROVE);
                    appIntent.putExtra(EXTRA_PENDING_ID, pendingId);
                    appIntent.putExtra("notif_id", notifId);
                    PendingIntent pApp = PendingIntent.getService(this, notifId + 1, appIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

                    Intent rejIntent = new Intent(this, AgentNotificationService.class);
                    rejIntent.setAction(ACTION_REJECT);
                    rejIntent.putExtra(EXTRA_PENDING_ID, pendingId);
                    rejIntent.putExtra("notif_id", notifId);
                    PendingIntent pRej = PendingIntent.getService(this, notifId + 2, rejIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.KITKAT_WATCH) {
                        b.addAction(new Notification.Action.Builder(0, "✔ Duyệt", pApp).build());
                        b.addAction(new Notification.Action.Builder(0, "✖ Từ chối", pRej).build());
                    }
                }
            } else {
                b.setStyle(new Notification.BigTextStyle().bigText("⚠️ CẢNH BÁO LỆNH NGUY HIỂM (Mở ứng dụng để duyệt):\n" + actionCmd));
            }
        }

        nm.notify(notifId, b.build());
    }

    private Notification createRunningNotification() {
        Intent intent = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            b = new Notification.Builder(this, CHANNEL_ID);
        } else {
            b = new Notification.Builder(this);
        }

        return b.setContentTitle("Antigravity Mobile Remote")
                .setContentText("Dịch vụ giám sát Agent đang chạy ngầm sẵn sàng")
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentIntent(pi)
                .build();
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "Thông báo Agent", NotificationManager.IMPORTANCE_LOW);
            ch.setDescription("Thông báo độ ưu tiên thấp khi Agent hoàn tất, cần duyệt hoặc gặp lỗi");
            ch.setSound(null, null);
            ch.enableLights(false);
            ch.enableVibration(false);

            NotificationChannel dogCh = new NotificationChannel(WATCHDOG_CHANNEL_ID, "Chó robot canh agent (Watchdog)", NotificationManager.IMPORTANCE_LOW);
            dogCh.setDescription("Thông báo độ ưu tiên thấp từ chó robot giám sát Agent");
            dogCh.setSound(null, null);
            dogCh.enableLights(false);
            dogCh.enableVibration(false);

            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) {
                nm.createNotificationChannel(ch);
                nm.createNotificationChannel(dogCh);
            }
        }
    }

    private void vibrateOnce() {
        try {
            android.os.Vibrator v = (android.os.Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (v != null) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    v.vibrate(android.os.VibrationEffect.createOneShot(200, android.os.VibrationEffect.DEFAULT_AMPLITUDE));
                } else {
                    v.vibrate(200);
                }
            }
        } catch (Exception e) {}
    }

    @Override
    public void onDestroy() {
        isRunning = false;
        if (pollingThread != null) {
            pollingThread.interrupt();
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
