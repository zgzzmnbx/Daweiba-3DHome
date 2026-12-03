package cn.julongwan.p7bridge;

import android.app.Activity;
import android.appwidget.AppWidgetHost;
import android.appwidget.AppWidgetHostView;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.FrameLayout;
import android.widget.RemoteViews;
import android.widget.TextView;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;

public final class WidgetBridgeManager {
    public static final int HOST_ID = 0x4A4C5701;
    public static final int REQ_BIND_WIDGET = 4101;
    public static final int REQ_CONFIG_WIDGET = 4102;

    public static final String[] XPENG_PROVIDER_CLASSES = new String[]{
            "com.xiaopeng.common.car.widget.provider.WidgetProviderWide",
            "com.xiaopeng.common.car.widget.provider.WidgetProviderWideV2",
            "com.xiaopeng.common.car.widget.provider.WidgetProviderLarge",
            "com.xiaopeng.common.car.widget.provider.WidgetProviderSmall"
    };

    public static final String[] XPENG_PROVIDER_LABELS = new String[]{
            "4×2 宽组件",
            "4×2 V2 组件",
            "4×4 大组件",
            "2×2 小组件"
    };

    public interface StateListener {
        void onStateChanged();
    }

    private static WidgetBridgeManager instance;

    private final Context appContext;
    private final BridgePrefs prefs;
    private final AppWidgetManager appWidgetManager;
    private final BridgeWidgetHost widgetHost;
    private final WidgetParser parser = new WidgetParser();
    private final TelemetryPusher pusher = new TelemetryPusher();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private BridgeWidgetHostView hostView;
    private View lastRefreshView;
    private boolean listening = false;
    private boolean notifyListenerConnected = false;

    private TelemetryData latestWidgetData = new TelemetryData();
    private Boolean lastBleLocked = null;
    private TelemetryData latestNotifyOverlay = new TelemetryData();
    private String lastSyncBanner = "尚未同步";
    private Runnable pendingWidgetParse;
    private Runnable autoRefreshRunnable;
    private String inFlightFingerprint = "";
    private String lastDeferredFingerprint = "";
    private StateListener stateListener;

    private WidgetBridgeManager(Context context) {
        this.appContext = context.getApplicationContext();
        this.prefs = new BridgePrefs(appContext);
        this.appWidgetManager = AppWidgetManager.getInstance(appContext);
        this.widgetHost = new BridgeWidgetHost(appContext, HOST_ID, this);
        restoreBoundWidgetViewIfReady();
    }

    public static synchronized WidgetBridgeManager getInstance(Context context) {
        if (instance == null) {
            instance = new WidgetBridgeManager(context);
        }
        return instance;
    }

    public synchronized void setStateListener(StateListener listener) {
        this.stateListener = listener;
    }

    public BridgePrefs getPrefs() {
        return prefs;
    }

    public void ensureListening() {
        mainHandler.post(() -> {
            if (!listening) {
                try {
                    widgetHost.startListening();
                    listening = true;
                    BridgeLog.add("AppWidgetHost 已启动监听");
                } catch (Exception exc) {
                    BridgeLog.add("AppWidgetHost 启动失败: " + exc.getMessage());
                }
            }
            if (hostView == null) {
                restoreBoundWidgetViewIfReady();
            }
            if (autoRefreshRunnable == null) {
                rescheduleAutoRefresh();
            }
        });
    }

    public void rescheduleAutoRefresh() {
        mainHandler.post(() -> {
            if (autoRefreshRunnable != null) {
                mainHandler.removeCallbacks(autoRefreshRunnable);
                autoRefreshRunnable = null;
            }
            int min = prefs.getAutoRefreshMin();
            if (min > 0 && hasBoundWidget()) {
                final long delayMs = min * 60_000L;
                autoRefreshRunnable = () -> {
                    triggerWidgetRefreshInternal(true);
                    rescheduleAutoRefresh();
                };
                mainHandler.postDelayed(autoRefreshRunnable, delayMs);
            }
        });
    }

    public boolean hasBoundWidget() {
        int id = prefs.getBoundWidgetId();
        if (id == AppWidgetManager.INVALID_APPWIDGET_ID) return false;
        AppWidgetProviderInfo info = appWidgetManager.getAppWidgetInfo(id);
        return info != null && WidgetParser.XPENG_PACKAGE.equals(info.provider.getPackageName());
    }

    public String getBoundProviderLabel() {
        int id = prefs.getBoundWidgetId();
        if (id != AppWidgetManager.INVALID_APPWIDGET_ID) {
            AppWidgetProviderInfo info = appWidgetManager.getAppWidgetInfo(id);
            if (info != null) {
                String cls = info.provider.getClassName();
                for (int i = 0; i < XPENG_PROVIDER_CLASSES.length; i++) {
                    if (XPENG_PROVIDER_CLASSES[i].equals(cls)) {
                        return XPENG_PROVIDER_LABELS[i];
                    }
                }
                return info.provider.getShortClassName();
            }
        }
        return "未绑定";
    }

    public String getSelectedProviderClass() {
        return prefs.getBoundProviderClass();
    }

    public String getSelectedProviderLabel() {
        String cls = prefs.getBoundProviderClass();
        for (int i = 0; i < XPENG_PROVIDER_CLASSES.length; i++) {
            if (XPENG_PROVIDER_CLASSES[i].equals(cls)) {
                return XPENG_PROVIDER_LABELS[i];
            }
        }
        return "4×2 宽组件";
    }

    public void setSelectedProviderClass(String className) {
        prefs.setBoundProviderClass(className);
        notifyStateChanged();
    }

    public TelemetryData getMergedDisplayData() {
        TelemetryData out = latestWidgetData.copy();
        if (out.locked == null && latestNotifyOverlay.locked != null) {
            out.locked = latestNotifyOverlay.locked;
        }
        if (out.charging == null && latestNotifyOverlay.charging != null) {
            out.charging = latestNotifyOverlay.charging;
        }
        if (out.chargePowerKw == null && latestNotifyOverlay.chargePowerKw != null) {
            out.chargePowerKw = latestNotifyOverlay.chargePowerKw;
        }
        if (out.acOn == null && latestNotifyOverlay.acOn != null) {
            out.acOn = latestNotifyOverlay.acOn;
        }
        if (out.cabinTemp == null && latestNotifyOverlay.cabinTemp != null) {
            out.cabinTemp = latestNotifyOverlay.cabinTemp;
        }
        if ((out.updateLabel == null || out.updateLabel.isEmpty()) && !latestNotifyOverlay.updateLabel.isEmpty()) {
            out.updateLabel = latestNotifyOverlay.updateLabel;
        }
        if (out.sampledAtSec == null && latestNotifyOverlay.sampledAtSec != null) {
            out.sampledAtSec = latestNotifyOverlay.sampledAtSec;
        }
        return out;
    }

    public String getLastSyncBanner() {
        return lastSyncBanner;
    }

    public void setNotifyListenerConnected(boolean connected) {
        this.notifyListenerConnected = connected;
        notifyStateChanged();
    }

    public boolean isNotifyListenerConnected() {
        return notifyListenerConnected;
    }

    public AppWidgetProviderInfo findXpengProvider(String preferredClass) {
        List<AppWidgetProviderInfo> providers = appWidgetManager.getInstalledProvidersForPackage(
                WidgetParser.XPENG_PACKAGE, null
        );
        if (providers == null || providers.isEmpty()) {
            return null;
        }
        if (preferredClass != null) {
            for (AppWidgetProviderInfo p : providers) {
                if (preferredClass.equals(p.provider.getClassName())) {
                    return p;
                }
            }
        }
        for (String fallbackCls : XPENG_PROVIDER_CLASSES) {
            for (AppWidgetProviderInfo p : providers) {
                if (fallbackCls.equals(p.provider.getClassName())) {
                    return p;
                }
            }
        }
        return providers.get(0);
    }

    public void beginBindWidget(Activity activity, String preferredClass) {
        ensureListening();
        AppWidgetProviderInfo info = findXpengProvider(preferredClass);
        if (info == null) {
            BridgeLog.add("未检测到小鹏 App 桌面小组件 (com.xiaopeng.mycarinfo)");
            return;
        }

        int existingId = prefs.getBoundWidgetId();
        if (existingId != AppWidgetManager.INVALID_APPWIDGET_ID) {
            try {
                widgetHost.deleteAppWidgetId(existingId);
            } catch (Exception ignored) {
            }
            prefs.setBoundWidgetId(AppWidgetManager.INVALID_APPWIDGET_ID);
            hostView = null;
            lastRefreshView = null;
        }

        int newId = widgetHost.allocateAppWidgetId();
        Bundle options = buildOptionsForProvider(info);
        boolean allowed = appWidgetManager.bindAppWidgetIdIfAllowed(newId, info.provider, options);
        if (allowed) {
            finishBindWidget(activity, newId, info);
            return;
        }
        Intent intent = new Intent(AppWidgetManager.ACTION_APPWIDGET_BIND);
        intent.putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, newId);
        intent.putExtra(AppWidgetManager.EXTRA_APPWIDGET_PROVIDER, info.provider);
        intent.putExtra(AppWidgetManager.EXTRA_APPWIDGET_OPTIONS, options);
        activity.startActivityForResult(intent, REQ_BIND_WIDGET);
        BridgeLog.add("已发起系统授权弹窗: " + info.provider.getShortClassName());
    }

    public void handleActivityResult(Activity activity, int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_BIND_WIDGET) {
            int widgetId = data != null
                    ? data.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID)
                    : AppWidgetManager.INVALID_APPWIDGET_ID;
            if (resultCode == Activity.RESULT_OK && widgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
                AppWidgetProviderInfo info = appWidgetManager.getAppWidgetInfo(widgetId);
                finishBindWidget(activity, widgetId, info);
            } else {
                if (widgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
                    try {
                        widgetHost.deleteAppWidgetId(widgetId);
                    } catch (Exception ignored) {
                    }
                }
                BridgeLog.add("小组件绑定已取消");
                notifyStateChanged();
            }
        } else if (requestCode == REQ_CONFIG_WIDGET) {
            int widgetId = data != null
                    ? data.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, prefs.getBoundWidgetId())
                    : prefs.getBoundWidgetId();
            if (widgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
                AppWidgetProviderInfo info = appWidgetManager.getAppWidgetInfo(widgetId);
                completeViewCreation(widgetId, info);
            }
        }
    }

    private void finishBindWidget(Activity activity, int widgetId, AppWidgetProviderInfo info) {
        prefs.setBoundWidgetId(widgetId);
        if (info != null) {
            prefs.setBoundProviderClass(info.provider.getClassName());
        }
        BridgeLog.add("小组件绑定成功 (id=" + widgetId + ")");
        if (info != null && info.configure != null && activity != null) {
            try {
                widgetHost.startAppWidgetConfigureActivityForResult(
                        activity, widgetId, 0, REQ_CONFIG_WIDGET, null
                );
                return;
            } catch (Exception exc) {
                BridgeLog.add("跳过配置页: " + exc.getMessage());
            }
        }
        completeViewCreation(widgetId, info);
        rescheduleAutoRefresh();
    }

    public void unbindWidget() {
        int id = prefs.getBoundWidgetId();
        if (id != AppWidgetManager.INVALID_APPWIDGET_ID) {
            try {
                widgetHost.deleteAppWidgetId(id);
            } catch (Exception ignored) {
            }
        }
        prefs.setBoundWidgetId(AppWidgetManager.INVALID_APPWIDGET_ID);
        detachFromParent(hostView);
        hostView = null;
        lastRefreshView = null;
        latestWidgetData = new TelemetryData();
        rescheduleAutoRefresh();
        BridgeLog.add("已解除小组件绑定");
        notifyStateChanged();
    }

    private void restoreBoundWidgetViewIfReady() {
        int id = prefs.getBoundWidgetId();
        if (id == AppWidgetManager.INVALID_APPWIDGET_ID) return;
        AppWidgetProviderInfo info = appWidgetManager.getAppWidgetInfo(id);
        if (info == null || !WidgetParser.XPENG_PACKAGE.equals(info.provider.getPackageName())) {
            prefs.setBoundWidgetId(AppWidgetManager.INVALID_APPWIDGET_ID);
            return;
        }
        completeViewCreation(id, info);
    }

    private void completeViewCreation(int widgetId, AppWidgetProviderInfo info) {
        mainHandler.post(() -> {
            if (info == null) return;
            detachFromParent(hostView);
            AppWidgetHostView created = widgetHost.createView(appContext, widgetId, info);
            if (created instanceof BridgeWidgetHostView) {
                hostView = (BridgeWidgetHostView) created;
                hostView.setAppWidget(widgetId, info);
                hostView.updateAppWidgetOptions(buildOptionsForProvider(info));
                parseAndSync(hostView, false, "小组件初始化读取");
            }
            notifyStateChanged();
        });
    }

    public void attachPreview(FrameLayout container) {
        if (container == null) return;
        if (hostView == null) {
            restoreBoundWidgetViewIfReady();
        }
        if (hostView != null && hostView.getParent() == container) {
            return;
        }
        container.removeAllViews();
        if (hostView == null) {
            TextView empty = new TextView(container.getContext());
            empty.setText("未绑定小鹏桌面小组件");
            empty.setTextColor(0xFF8B949E);
            empty.setGravity(Gravity.CENTER);
            empty.setPadding(24, 36, 24, 36);
            container.addView(empty, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
            ));
            return;
        }
        detachFromParent(hostView);
        int heightPx = previewHeightPx(container.getContext(), prefs.getBoundProviderClass());
        container.addView(hostView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                heightPx
        ));
    }

    public void detachPreview(ViewGroup container) {
        if (hostView != null && hostView.getParent() == container) {
            container.removeView(hostView);
        }
    }

    private static void detachFromParent(View view) {
        if (view == null) return;
        ViewParent p = view.getParent();
        if (p instanceof ViewGroup) {
            ((ViewGroup) p).removeView(view);
        }
    }

    private Bundle buildOptionsForProvider(AppWidgetProviderInfo info) {
        float density = appContext.getResources().getDisplayMetrics().density;
        int wDp = info != null && info.minWidth > 0 ? Math.max(160, Math.round(info.minWidth / density)) : 320;
        int hDp = info != null && info.minHeight > 0 ? Math.max(150, Math.round(info.minHeight / density)) : 175;
        String cls = info != null ? info.provider.getClassName() : prefs.getBoundProviderClass();
        if (cls.endsWith("WidgetProviderWide") || cls.endsWith("WidgetProviderWideV2")) {
            wDp = Math.max(wDp, 320);
            hDp = Math.max(hDp, 170);
        } else if (cls.endsWith("WidgetProviderLarge")) {
            wDp = Math.max(wDp, 320);
            hDp = Math.max(hDp, 300);
        }
        Bundle b = new Bundle();
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, wDp);
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, Math.max(wDp, 360));
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, hDp);
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, hDp + 40);
        return b;
    }

    private static int previewHeightPx(Context context, String providerClass) {
        float density = context.getResources().getDisplayMetrics().density;
        int dp = 188;
        if (providerClass != null && providerClass.endsWith("WidgetProviderLarge")) {
            dp = 316;
        } else if (providerClass != null && providerClass.endsWith("WidgetProviderSmall")) {
            dp = 164;
        }
        return Math.round(dp * density);
    }

    void onHostViewUpdated(final BridgeWidgetHostView view) {
        if (pendingWidgetParse != null) {
            mainHandler.removeCallbacks(pendingWidgetParse);
        }
        pendingWidgetParse = () -> {
            pendingWidgetParse = null;
            parseAndSync(view, true, "小组件更新");
        };
        mainHandler.postDelayed(pendingWidgetParse, 600L);
    }

    private void parseAndSync(View view, boolean allowAutoPush, String reason) {
        if (view == null) return;
        WidgetParser.ParsedWidgetResult res = parser.parse(appContext, view);
        if (res.refreshView != null) {
            lastRefreshView = res.refreshView;
        }
        if (res.data.hasEffectiveReading()) {
            if (res.data.updateLabel != null && !res.data.updateLabel.isEmpty()) {
                res.data.note = res.data.updateLabel;
            }
            boolean changed = !res.data.fingerprint().equals(latestWidgetData.fingerprint());
            latestWidgetData = res.data;
            if (changed) {
                BridgeLog.add("读取小组件: " + res.data.formatShortSummary()
                        + (res.data.updateLabel.isEmpty() ? "" : " (" + res.data.updateLabel + ")"));
            }
            if (allowAutoPush && prefs.isAutoSyncEnabled() && prefs.hasToken()) {
                maybePushTelemetry(res.data.copy(), false, reason, true);
            }
        }
        notifyStateChanged();
    }

    public void triggerWidgetRefresh() {
        triggerWidgetRefreshInternal(false);
    }

    private void triggerWidgetRefreshInternal(boolean fromTimer) {
        ensureListening();
        if (hostView == null || !hasBoundWidget()) {
            if (!fromTimer) {
                BridgeLog.add("尚未绑定小鹏小组件，无法触发刷新");
            }
            return;
        }
        if (lastRefreshView == null) {
            WidgetParser.ParsedWidgetResult res = parser.parse(appContext, hostView);
            lastRefreshView = res.refreshView;
        }
        if (lastRefreshView != null) {
            boolean dispatched = clickClickableTarget(lastRefreshView);
            BridgeLog.add(fromTimer
                    ? (dispatched ? "定时触发小组件刷新" : "定时刷新未响应")
                    : (dispatched ? "已点击小组件刷新按钮" : "尝试触发小组件刷新未响应"));
            mainHandler.postDelayed(() -> {
                if (hostView != null) {
                    parseAndSync(hostView, true, fromTimer ? "定时刷新回读" : "手动刷新回读");
                }
            }, 1500L);
        } else if (!fromTimer) {
            BridgeLog.add("当前小组件布局未暴露刷新按钮，请点“立即同步”重读");
        }
    }

    private static boolean clickClickableTarget(View target) {
        View cur = target;
        while (cur != null) {
            if (cur.hasOnClickListeners() || cur.isClickable()) {
                if (cur.performClick()) {
                    return true;
                }
            }
            ViewParent parent = cur.getParent();
            cur = parent instanceof View ? (View) parent : null;
        }
        return target.performClick();
    }

    public void pushNowManual() {
        if (hostView != null) {
            WidgetParser.ParsedWidgetResult res = parser.parse(appContext, hostView);
            if (res.refreshView != null) lastRefreshView = res.refreshView;
            if (res.data.hasEffectiveReading()) {
                latestWidgetData = res.data;
            }
        }
        TelemetryData payloadData = getMergedDisplayData();
        if (!payloadData.hasEffectiveReading()) {
            BridgeLog.add("暂无有效车况读数，请先绑定小组件或等待通知更新");
            lastSyncBanner = "暂无有效读数";
            notifyStateChanged();
            return;
        }
        payloadData.source = "widget_bridge";
        if (payloadData.updateLabel != null && !payloadData.updateLabel.isEmpty()) {
            payloadData.note = payloadData.updateLabel;
        }
        maybePushTelemetry(payloadData, true, "手动同步", false);
    }

    public void handleNotificationCandidate(
            String channelId,
            String combinedText,
            Boolean parsedLocked,
            Boolean parsedCharging,
            Double parsedPowerKw,
            Boolean parsedAcOn,
            Double parsedCabinTemp,
            Double parsedSoc,
            Double parsedRangeKm,
            long postTimeMs
    ) {
        long tsSec = postTimeMs > 0 ? postTimeMs / 1000L : System.currentTimeMillis() / 1000L;
        if ("BLEService".equals(channelId)) {
            if (parsedLocked == null) {
                return;
            }
            boolean changed = lastBleLocked == null || !lastBleLocked.equals(parsedLocked);
            lastBleLocked = parsedLocked;
            latestNotifyOverlay.locked = parsedLocked;
            notifyStateChanged();
            if (!changed) {
                return;
            }
            TelemetryData ble = new TelemetryData();
            ble.locked = parsedLocked;
            ble.rawText = combinedText;
            ble.source = "phone_notify";
            ble.sampledAtSec = tsSec;
            BridgeLog.add("蓝牙钥匙状态变化: " + (parsedLocked ? "车辆已锁" : "车辆未锁"));
            if (prefs.isAutoSyncEnabled() && prefs.hasToken()) {
                maybePushTelemetry(ble, false, "蓝牙状态", false);
            }
            return;
        }

        boolean anyNotifyMetric = parsedSoc != null || parsedRangeKm != null || parsedCharging != null
                || parsedPowerKw != null || parsedLocked != null || parsedAcOn != null || parsedCabinTemp != null;
        if (!anyNotifyMetric) {
            return;
        }

        if (parsedLocked != null) latestNotifyOverlay.locked = parsedLocked;
        if (parsedCharging != null) latestNotifyOverlay.charging = parsedCharging;
        if (parsedPowerKw != null) latestNotifyOverlay.chargePowerKw = parsedPowerKw;
        if (parsedAcOn != null) latestNotifyOverlay.acOn = parsedAcOn;
        if (parsedCabinTemp != null) latestNotifyOverlay.cabinTemp = parsedCabinTemp;

        TelemetryData evt = new TelemetryData();
        evt.soc = parsedSoc;
        evt.rangeKm = parsedRangeKm;
        evt.charging = parsedCharging;
        evt.chargePowerKw = parsedPowerKw;
        evt.locked = parsedLocked;
        evt.acOn = parsedAcOn;
        evt.cabinTemp = parsedCabinTemp;
        evt.rawText = combinedText;
        evt.source = "phone_notify";
        evt.sampledAtSec = tsSec;
        BridgeLog.add("小鹏通知事件: " + evt.formatShortSummary());
        notifyStateChanged();
        if (prefs.isAutoSyncEnabled() && prefs.hasToken()) {
            maybePushTelemetry(evt, false, "通知上报", false);
        }
    }

    private void maybePushTelemetry(TelemetryData data, boolean force, String reason, boolean isWidgetAuto) {
        if (!prefs.hasToken()) {
            if (force) {
                BridgeLog.add("尚未配置聚龙湾推送令牌");
                lastSyncBanner = "请先填写推送令牌";
                notifyStateChanged();
            }
            return;
        }
        String fp = data.fingerprint();
        if (!force && (fp.equals(inFlightFingerprint) || fp.equals(prefs.getLastFingerprint()))) {
            return;
        }
        if (!force && isWidgetAuto) {
            int minMin = prefs.getMinPushIntervalMin();
            long lastWidgetMs = prefs.getLastWidgetPushMs();
            long nowMs = System.currentTimeMillis();
            if (minMin > 0 && lastWidgetMs > 0 && (nowMs - lastWidgetMs) < minMin * 60_000L) {
                if (!fp.equals(lastDeferredFingerprint)) {
                    lastDeferredFingerprint = fp;
                    BridgeLog.add("未满 " + minMin + " 分钟上报间隔，暂缓自动上报");
                }
                return;
            }
        }
        final JSONObject payload;
        try {
            payload = data.toJson();
        } catch (JSONException exc) {
            BridgeLog.add("序列化车况 JSON 失败: " + exc.getMessage());
            return;
        }
        inFlightFingerprint = fp;
        String endpoint = prefs.getEndpointUrl();
        String token = prefs.getToken();
        pusher.pushAsync(endpoint, token, payload, reason, (ok, code, summary) -> {
            inFlightFingerprint = "";
            BridgeLog.add(summary);
            lastSyncBanner = summary;
            if (ok) {
                prefs.setLastFingerprint(fp);
                lastDeferredFingerprint = "";
                prefs.setLastSummary(data.formatShortSummary());
                long nowMs = System.currentTimeMillis();
                prefs.setLastSyncTimeMs(nowMs);
                if (isWidgetAuto || "widget_bridge".equals(data.source)) {
                    prefs.setLastWidgetPushMs(nowMs);
                }
            }
            notifyStateChanged();
        });
    }

    private void notifyStateChanged() {
        mainHandler.post(() -> {
            if (stateListener != null) {
                stateListener.onStateChanged();
            }
        });
    }

    private static final class BridgeWidgetHost extends AppWidgetHost {
        private final WidgetBridgeManager manager;

        BridgeWidgetHost(Context context, int hostId, WidgetBridgeManager manager) {
            super(context, hostId);
            this.manager = manager;
        }

        @Override
        protected AppWidgetHostView onCreateView(Context context, int appWidgetId, AppWidgetProviderInfo appWidget) {
            return new BridgeWidgetHostView(context, manager);
        }
    }

    public static final class BridgeWidgetHostView extends AppWidgetHostView {
        private final WidgetBridgeManager manager;

        public BridgeWidgetHostView(Context context, WidgetBridgeManager manager) {
            super(context);
            this.manager = manager;
        }

        @Override
        public void updateAppWidget(RemoteViews remoteViews) {
            super.updateAppWidget(remoteViews);
            manager.onHostViewUpdated(this);
        }

        @Override
        protected View getDefaultView() {
            TextView tv = new TextView(getContext());
            tv.setText("等待小鹏桌面小组件数据…");
            tv.setTextColor(0xFF8B949E);
            tv.setGravity(Gravity.CENTER);
            tv.setPadding(24, 24, 24, 24);
            return tv;
        }
    }
}
