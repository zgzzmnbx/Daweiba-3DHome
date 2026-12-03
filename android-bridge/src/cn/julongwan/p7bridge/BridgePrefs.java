package cn.julongwan.p7bridge;

import android.appwidget.AppWidgetManager;
import android.content.Context;
import android.content.SharedPreferences;

public final class BridgePrefs {
    public static final String PREFS_NAME = "jlw_p7_bridge";
    public static final String DEFAULT_ENDPOINT = "https://118.196.107.182:1286/api/vehicle";
    public static final String LAN_ENDPOINT = "http://192.168.31.102:1286/api/vehicle";
    public static final String TAILSCALE_ENDPOINT = "http://100.89.168.97:18765/api/vehicle";
    public static final String DEFAULT_PROVIDER_CLASS =
            "com.xiaopeng.common.car.widget.provider.WidgetProviderWide";

    private static final String KEY_ENDPOINT = "endpoint_url";
    private static final String KEY_TOKEN = "vehicle_token";
    private static final String KEY_WIDGET_ID = "bound_widget_id";
    private static final String KEY_PROVIDER_CLASS = "bound_provider_class";
    private static final String KEY_AUTO_SYNC = "auto_sync_enabled";
    private static final String KEY_AUTO_REFRESH_MIN = "auto_refresh_min";
    private static final String KEY_MIN_PUSH_INTERVAL_MIN = "min_push_interval_min";
    private static final String KEY_LAST_WIDGET_PUSH_MS = "last_widget_push_ms";
    private static final String KEY_LAST_FINGERPRINT = "last_pushed_fingerprint";
    private static final String KEY_LAST_SUMMARY = "last_summary_text";
    private static final String KEY_LAST_SYNC_TIME = "last_sync_time";

    private final SharedPreferences prefs;

    public BridgePrefs(Context context) {
        this.prefs = context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public String getEndpointUrl() {
        String val = prefs.getString(KEY_ENDPOINT, DEFAULT_ENDPOINT);
        return (val == null || val.trim().isEmpty()) ? DEFAULT_ENDPOINT : val.trim();
    }

    public void setEndpointUrl(String url) {
        String cleaned = url == null ? "" : url.trim();
        if (cleaned.isEmpty()) {
            cleaned = DEFAULT_ENDPOINT;
        }
        prefs.edit().putString(KEY_ENDPOINT, cleaned).apply();
    }

    public String getToken() {
        String val = prefs.getString(KEY_TOKEN, "");
        return val == null ? "" : val.trim();
    }

    public void setToken(String token) {
        prefs.edit().putString(KEY_TOKEN, token == null ? "" : token.trim()).apply();
    }

    public boolean hasToken() {
        return !getToken().isEmpty();
    }

    public int getBoundWidgetId() {
        return prefs.getInt(KEY_WIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID);
    }

    public void setBoundWidgetId(int widgetId) {
        prefs.edit().putInt(KEY_WIDGET_ID, widgetId).apply();
    }

    public String getBoundProviderClass() {
        String val = prefs.getString(KEY_PROVIDER_CLASS, DEFAULT_PROVIDER_CLASS);
        return (val == null || val.trim().isEmpty()) ? DEFAULT_PROVIDER_CLASS : val.trim();
    }

    public void setBoundProviderClass(String className) {
        String cleaned = className == null ? "" : className.trim();
        if (cleaned.isEmpty()) {
            cleaned = DEFAULT_PROVIDER_CLASS;
        }
        prefs.edit().putString(KEY_PROVIDER_CLASS, cleaned).apply();
    }

    public boolean isAutoSyncEnabled() {
        return prefs.getBoolean(KEY_AUTO_SYNC, true);
    }

    public void setAutoSyncEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_AUTO_SYNC, enabled).apply();
    }

    public int getAutoRefreshMin() {
        return Math.max(0, prefs.getInt(KEY_AUTO_REFRESH_MIN, 0));
    }

    public void setAutoRefreshMin(int minutes) {
        prefs.edit().putInt(KEY_AUTO_REFRESH_MIN, Math.max(0, minutes)).apply();
    }

    public int getMinPushIntervalMin() {
        return Math.max(0, prefs.getInt(KEY_MIN_PUSH_INTERVAL_MIN, 30));
    }

    public void setMinPushIntervalMin(int minutes) {
        prefs.edit().putInt(KEY_MIN_PUSH_INTERVAL_MIN, Math.max(0, minutes)).apply();
    }

    public long getLastWidgetPushMs() {
        return prefs.getLong(KEY_LAST_WIDGET_PUSH_MS, 0L);
    }

    public void setLastWidgetPushMs(long ms) {
        prefs.edit().putLong(KEY_LAST_WIDGET_PUSH_MS, ms).apply();
    }

    public String getLastFingerprint() {
        return prefs.getString(KEY_LAST_FINGERPRINT, "");
    }

    public void setLastFingerprint(String fp) {
        prefs.edit().putString(KEY_LAST_FINGERPRINT, fp == null ? "" : fp).apply();
    }

    public String getLastSummary() {
        return prefs.getString(KEY_LAST_SUMMARY, "");
    }

    public void setLastSummary(String summary) {
        prefs.edit().putString(KEY_LAST_SUMMARY, summary == null ? "" : summary).apply();
    }

    public long getLastSyncTimeMs() {
        return prefs.getLong(KEY_LAST_SYNC_TIME, 0L);
    }

    public void setLastSyncTimeMs(long ms) {
        prefs.edit().putLong(KEY_LAST_SYNC_TIME, ms).apply();
    }
}
