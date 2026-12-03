package cn.julongwan.p7bridge;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class TelemetryPusher {
    public interface Callback {
        void onComplete(boolean ok, int statusCode, String summary);
    }

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    public void pushAsync(
            final String endpointUrl,
            final String token,
            final JSONObject payload,
            final String reason,
            final Callback callback
    ) {
        executor.execute(() -> {
            if (endpointUrl == null || (!endpointUrl.startsWith("https://") && !endpointUrl.startsWith("http://"))) {
                notifyResult(callback, false, 0, "接口地址需以 https:// 或 http:// 开头");
                return;
            }
            if (token == null || token.trim().isEmpty()) {
                notifyResult(callback, false, 0, "请先填写聚龙湾推送令牌");
                return;
            }

            HttpURLConnection conn = null;
            try {
                URL url = new URL(endpointUrl.trim());
                conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(10_000);
                conn.setReadTimeout(12_000);
                conn.setDoOutput(true);
                conn.setUseCaches(false);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                conn.setRequestProperty("Accept", "application/json");
                conn.setRequestProperty("X-Vehicle-Token", token.trim());
                conn.setRequestProperty("User-Agent", "JulongwanP7Bridge/0.1.0");

                byte[] bodyBytes = payload.toString().getBytes(StandardCharsets.UTF_8);
                conn.setFixedLengthStreamingMode(bodyBytes.length);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(bodyBytes);
                    os.flush();
                }

                int code = conn.getResponseCode();
                InputStream stream = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
                String respText = readAll(stream);

                if (code >= 200 && code < 300) {
                    String okMsg = formatSuccessSummary(reason, respText, code);
                    notifyResult(callback, true, code, okMsg);
                } else {
                    String errMsg = formatHttpError(code, respText);
                    notifyResult(callback, false, code, errMsg);
                }
            } catch (Exception exc) {
                String cls = exc.getClass().getSimpleName();
                String detail = exc.getMessage() == null ? "" : exc.getMessage();
                notifyResult(callback, false, 0, "请求失败 (" + cls + "): " + detail);
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
        });
    }

    private void notifyResult(Callback callback, boolean ok, int statusCode, String summary) {
        if (callback == null) return;
        mainHandler.post(() -> callback.onComplete(ok, statusCode, summary));
    }

    private static String formatSuccessSummary(String reason, String respText, int code) {
        try {
            JSONObject obj = new JSONObject(respText);
            StringBuilder sb = new StringBuilder();
            sb.append(reason).append(" 成功 (").append(code).append(")");
            if (!obj.isNull("soc") || !obj.isNull("range_km")) {
                sb.append(": ");
                if (!obj.isNull("soc")) sb.append(obj.optString("soc")).append('%');
                if (!obj.isNull("range_km")) sb.append(" · ").append(obj.optString("range_km")).append("km");
            }
            if (!obj.isNull("locked")) {
                sb.append(obj.optBoolean("locked") ? " · 已锁" : " · 已解锁");
            }
            return sb.toString();
        } catch (Exception ignored) {
            return reason + " 成功 (" + code + ")";
        }
    }

    private static String formatHttpError(int code, String respText) {
        String serverErr = "";
        try {
            JSONObject obj = new JSONObject(respText);
            serverErr = obj.optString("error", "");
        } catch (Exception ignored) {
            serverErr = "";
        }
        if (code == 401) return "推送令牌无效或未配置 (401)";
        if (code == 429) return "令牌验证失败过多，已暂时锁定 (429)";
        if (code == 400) return "车况格式被拒 (400)" + (serverErr.isEmpty() ? "" : ": " + serverErr);
        return "HTTP " + code + (serverErr.isEmpty() ? "" : ": " + serverErr);
    }

    private static String readAll(InputStream is) {
        if (is == null) return "";
        try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
                if (sb.length() > 4096) break;
            }
            return sb.toString();
        } catch (Exception ignored) {
            return "";
        }
    }
}
