package jp.local.jobcanreminder;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;
import org.json.JSONObject;
import java.time.OffsetDateTime;
import java.time.Instant;

public class ReminderMessagingService extends FirebaseMessagingService {
    @Override public void onNewToken(String token) {
        try { Api.register(this,token); } catch(Exception ignored) { /* no queued registration */ }
    }
    @Override public void onMessageReceived(RemoteMessage message) {
        try {
            if (Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED) return;
            String event = message.getData().get("event_id"); if (event==null) return;
            // Private API must be reachable now. Do not create WorkManager/retry jobs.
            JSONObject reminder = Api.post(this,"/v1/reminders/claim",new JSONObject().put("device_id",Api.deviceId(this)).put("event_id",event));
            if (reminder==null || !OffsetDateTime.parse(reminder.getString("expires_at")).toInstant().isAfter(Instant.now())) return;
            NotificationManager manager = getSystemService(NotificationManager.class);
            manager.createNotificationChannel(new NotificationChannel("attendance","打刻忘れ",NotificationManager.IMPORTANCE_HIGH));
            Intent intent = new Intent(Intent.ACTION_VIEW,Uri.parse("https://id.jobcan.jp/users/sign_in"));
            PendingIntent open = PendingIntent.getActivity(this,0,intent,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
            Notification notification = new Notification.Builder(this,"attendance")
                .setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(reminder.getString("title"))
                .setContentText(reminder.getString("body")).setContentIntent(open).setAutoCancel(true)
                .setTimeoutAfter(60000).build();
            manager.notify(event.hashCode(),notification);
        } catch(Exception ignored) { /* offline or unknown: silent, no backlog */ }
    }
}
