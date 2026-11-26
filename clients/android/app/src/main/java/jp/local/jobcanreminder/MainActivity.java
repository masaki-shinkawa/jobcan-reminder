package jp.local.jobcanreminder;

import android.Manifest;
import android.app.Activity;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.widget.*;
import com.google.firebase.messaging.FirebaseMessaging;

public class MainActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL); layout.setPadding(40,60,40,40);
        TextView title = new TextView(this); title.setText("ジョブカン打刻忘れ通知"); title.setTextSize(23); layout.addView(title);
        EditText url = new EditText(this); url.setSingleLine(); url.setHint("http://192.168.1.100:8080"); url.setText(Api.prefs(this).getString("url", "")); layout.addView(url);
        EditText token = new EditText(this); token.setSingleLine(); token.setHint("API_TOKEN"); token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD); token.setText(Api.prefs(this).getString("token", "")); layout.addView(token);
        Button save = new Button(this); save.setText("保存して端末登録"); layout.addView(save);
        TextView result = new TextView(this); layout.addView(result);
        save.setOnClickListener(v -> {
            try {
                String base = Api.validate(url.getText().toString().trim());
                String secret = token.getText().toString().trim(); if (secret.length()<32) throw new Exception();
                Api.prefs(this).edit().putString("url",base).putString("token",secret).commit();
                result.setText("登録中…");
                FirebaseMessaging.getInstance().getToken().addOnSuccessListener(fcm -> new Thread(() -> {
                    try { Api.register(this, fcm); runOnUiThread(() -> result.setText("登録しました。通知時にLAN接続と打刻状態を確認します。")); }
                    catch(Exception e) { runOnUiThread(() -> result.setText("登録できませんでした。LAN/VPN接続後、もう一度押してください。")); }
                }).start()).addOnFailureListener(e -> result.setText("FCMトークンを取得できませんでした。"));
            } catch(Exception e) { result.setText("プライベートIPのURLと32文字以上のトークンを入力してください。"); }
        });
        setContentView(layout);
        if (Build.VERSION.SDK_INT>=33) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},1);
    }
}
