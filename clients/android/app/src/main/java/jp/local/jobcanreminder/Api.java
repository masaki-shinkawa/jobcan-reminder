package jp.local.jobcanreminder;

import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONObject;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.Inet4Address;
import java.net.Inet6Address;
import java.net.Proxy;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.io.ByteArrayOutputStream;
import java.util.UUID;

final class Api {
    static SharedPreferences prefs(Context c) { return c.getSharedPreferences("config", Context.MODE_PRIVATE); }
    static synchronized String deviceId(Context c) {
        String id = prefs(c).getString("device_id", "");
        if (id.isEmpty()) { id = "android-" + UUID.randomUUID(); prefs(c).edit().putString("device_id", id).commit(); }
        return id;
    }
    static String validate(String value) throws Exception {
        URI u = new URI(value);
        if (!("http".equals(u.getScheme()) || "https".equals(u.getScheme())) || u.getUserInfo() != null
                || u.getQuery() != null || u.getFragment() != null || u.getHost() == null
                || !(u.getPath().isEmpty() || "/".equals(u.getPath()))) throw new Exception("LAN IP URL required");
        String host = u.getHost().replace("[", "").replace("]", "");
        // No DNS: literal IPv4 or IPv6 only.
        if (!host.matches("[0-9.]+") && !host.matches("[0-9a-fA-F:]+")) throw new Exception("IP required");
        InetAddress a = InetAddress.getByName(host);
        byte[] b = a.getAddress();
        boolean allowed = a.isLoopbackAddress();
        if (a instanceof Inet4Address) allowed |= (b[0]&255)==10 || ((b[0]&255)==172 && (b[1]&255)>=16 && (b[1]&255)<=31) || ((b[0]&255)==192 && (b[1]&255)==168);
        if (a instanceof Inet6Address) allowed |= (b[0]&0xfe)==0xfc;
        if (!allowed) throw new Exception("Private IP required");
        return value.replaceAll("/$", "");
    }
    static JSONObject post(Context c, String path, JSONObject body) throws Exception {
        SharedPreferences p = prefs(c);
        String base = validate(p.getString("url", ""));
        HttpURLConnection connection = (HttpURLConnection)new URI(base+path).toURL().openConnection(Proxy.NO_PROXY);
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(1500); connection.setReadTimeout(2000);
            connection.setRequestMethod("POST"); connection.setDoOutput(true);
            connection.setRequestProperty("Authorization", "Bearer "+p.getString("token", ""));
            connection.setRequestProperty("Content-Type", "application/json");
            try (var out = connection.getOutputStream()) { out.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
            int status = connection.getResponseCode();
            if (status == 204) return null;
            if (status != 200) throw new Exception("API unavailable");
            try (var in = connection.getInputStream(); var out = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[2048]; int count;
                while ((count = in.read(buffer)) != -1) { out.write(buffer,0,count); if (out.size()>8192) throw new Exception("Response too large"); }
                return new JSONObject(out.toString("UTF-8"));
            }
        } finally { connection.disconnect(); }
    }
    static void register(Context c, String token) throws Exception {
        post(c, "/v1/devices", new JSONObject().put("device_id", deviceId(c)).put("platform", "android").put("fcm_token", token));
    }
}
