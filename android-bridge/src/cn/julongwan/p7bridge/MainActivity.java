package cn.julongwan.p7bridge;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

public final class MainActivity extends Activity {
    private static final int[] AUTO_REFRESH_VALUES = {0, 30, 60, 120, 240};
    private static final String[] AUTO_REFRESH_LABELS = {
            "关闭（跟随小鹏，最省电）",
            "每 30 分钟",
            "每 1 小时",
            "每 2 小时",
            "每 4 小时"
    };

    private static final int[] MIN_PUSH_VALUES = {0, 15, 30, 60, 120};
    private static final String[] MIN_PUSH_LABELS = {
            "有变化即报",
            "15 分钟",
            "30 分钟（默认）",
            "1 小时",
            "2 小时"
    };

    private WidgetBridgeManager manager;
    private BridgePrefs prefs;

    private TextView tvOverallBadge;
    private TextView tvSoc;
    private TextView tvRange;
    private TextView tvLock;
    private TextView tvMetaStatus;
    private FrameLayout widgetPreviewContainer;
    private TextView tvWidgetState;
    private TextView tvNotifyState;
    private Button btnBindWidget;
    private Button btnUnbindWidget;
    private EditText etEndpoint;
    private EditText etToken;
    private TextView tvAutoRefreshVal;
    private TextView tvMinPushVal;
    private Switch swAutoSync;
    private TextView tvLogs;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        manager = WidgetBridgeManager.getInstance(this);
        prefs = manager.getPrefs();

        ScrollView rootScroll = findViewById(R.id.root_scroll);
        applySystemBarInsets(rootScroll);

        tvOverallBadge = findViewById(R.id.tv_overall_badge);
        tvSoc = findViewById(R.id.tv_soc);
        tvRange = findViewById(R.id.tv_range);
        tvLock = findViewById(R.id.tv_lock);
        tvMetaStatus = findViewById(R.id.tv_meta_status);
        widgetPreviewContainer = findViewById(R.id.widget_preview_container);
        tvWidgetState = findViewById(R.id.tv_widget_state);
        tvNotifyState = findViewById(R.id.tv_notify_state);
        btnBindWidget = findViewById(R.id.btn_bind_widget);
        btnUnbindWidget = findViewById(R.id.btn_unbind_widget);
        etEndpoint = findViewById(R.id.et_endpoint);
        etToken = findViewById(R.id.et_token);
        tvAutoRefreshVal = findViewById(R.id.tv_auto_refresh_val);
        tvMinPushVal = findViewById(R.id.tv_min_push_val);
        swAutoSync = findViewById(R.id.sw_auto_sync);
        tvLogs = findViewById(R.id.tv_logs);

        etEndpoint.setText(prefs.getEndpointUrl());
        etToken.setText(prefs.getToken());
        swAutoSync.setChecked(prefs.isAutoSyncEnabled());

        findViewById(R.id.btn_refresh_widget).setOnClickListener(v -> manager.triggerWidgetRefresh());
        findViewById(R.id.btn_push_now).setOnClickListener(v -> {
            saveConfigQuietly();
            manager.pushNowManual();
        });

        btnBindWidget.setOnClickListener(v -> manager.beginBindWidget(this, manager.getSelectedProviderClass()));
        findViewById(R.id.btn_switch_widget).setOnClickListener(v -> showProviderPicker());
        btnUnbindWidget.setOnClickListener(v -> {
            manager.unbindWidget();
            tvAutoRefreshVal.setText(formatAutoRefresh(prefs.getAutoRefreshMin()));
        tvMinPushVal.setText(formatMinPush(prefs.getMinPushIntervalMin()));

        manager.attachPreview(widgetPreviewContainer);
        });

        findViewById(R.id.btn_open_notify_settings).setOnClickListener(v -> openNotificationListenerSettings());
        findViewById(R.id.btn_app_settings).setOnClickListener(v -> openAppDetailsSettings(getPackageName()));
        findViewById(R.id.btn_xpeng_settings).setOnClickListener(v -> openAppDetailsSettings(WidgetParser.XPENG_PACKAGE));

        findViewById(R.id.btn_preset_public).setOnClickListener(v -> etEndpoint.setText(BridgePrefs.DEFAULT_ENDPOINT));
        findViewById(R.id.btn_preset_lan).setOnClickListener(v -> etEndpoint.setText(BridgePrefs.LAN_ENDPOINT));
        findViewById(R.id.btn_preset_ts).setOnClickListener(v -> etEndpoint.setText(BridgePrefs.TAILSCALE_ENDPOINT));

        findViewById(R.id.btn_set_auto_refresh).setOnClickListener(v -> showAutoRefreshPicker());
        findViewById(R.id.btn_set_min_push).setOnClickListener(v -> showMinPushPicker());

        swAutoSync.setOnCheckedChangeListener((btn, checked) -> {
            prefs.setAutoSyncEnabled(checked);
            BridgeLog.add(checked ? "已开启自动变化上报" : "已暂停自动上报（仍可手动同步）");
        });

        findViewById(R.id.btn_save_config).setOnClickListener(v -> {
            saveConfigQuietly();
            Toast.makeText(this, "配置已保存", Toast.LENGTH_SHORT).show();
            refreshUi();
        });
    }

    @Override
    protected void onStart() {
        super.onStart();
        manager.ensureListening();
        BridgeLog.setListener(this::refreshLogs);
        manager.setStateListener(this::refreshUi);
        tvAutoRefreshVal.setText(formatAutoRefresh(prefs.getAutoRefreshMin()));
        tvMinPushVal.setText(formatMinPush(prefs.getMinPushIntervalMin()));

        manager.attachPreview(widgetPreviewContainer);
        refreshUi();
        refreshLogs();
    }

    @Override
    protected void onStop() {
        super.onStop();
        BridgeLog.setListener(null);
        manager.setStateListener(null);
        manager.detachPreview(widgetPreviewContainer);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        manager.handleActivityResult(this, requestCode, resultCode, data);
        tvAutoRefreshVal.setText(formatAutoRefresh(prefs.getAutoRefreshMin()));
        tvMinPushVal.setText(formatMinPush(prefs.getMinPushIntervalMin()));

        manager.attachPreview(widgetPreviewContainer);
        refreshUi();
    }

    private void saveConfigQuietly() {
        String endpoint = etEndpoint.getText() == null ? "" : etEndpoint.getText().toString().trim();
        String token = etToken.getText() == null ? "" : etToken.getText().toString().trim();
        prefs.setEndpointUrl(endpoint);
        prefs.setToken(token);
        etEndpoint.setText(prefs.getEndpointUrl());
    }

    private void showProviderPicker() {
        String currentCls = manager.getSelectedProviderClass();
        int checked = 0;
        for (int i = 0; i < WidgetBridgeManager.XPENG_PROVIDER_CLASSES.length; i++) {
            if (WidgetBridgeManager.XPENG_PROVIDER_CLASSES[i].equals(currentCls)) {
                checked = i;
                break;
            }
        }
        new AlertDialog.Builder(this)
                .setTitle("选择小鹏小组件规格")
                .setSingleChoiceItems(WidgetBridgeManager.XPENG_PROVIDER_LABELS, checked, (dialog, which) -> {
                    String chosen = WidgetBridgeManager.XPENG_PROVIDER_CLASSES[which];
                    manager.setSelectedProviderClass(chosen);
                    dialog.dismiss();
                    manager.beginBindWidget(this, chosen);
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showAutoRefreshPicker() {
        int curr = prefs.getAutoRefreshMin();
        int checked = 0;
        for (int i = 0; i < AUTO_REFRESH_VALUES.length; i++) {
            if (AUTO_REFRESH_VALUES[i] == curr) {
                checked = i;
                break;
            }
        }
        new AlertDialog.Builder(this)
                .setTitle("设置主动刷新小组件频率")
                .setSingleChoiceItems(AUTO_REFRESH_LABELS, checked, (dialog, which) -> {
                    int val = AUTO_REFRESH_VALUES[which];
                    prefs.setAutoRefreshMin(val);
                    manager.rescheduleAutoRefresh();
                    BridgeLog.add("主动刷新频率已设为: " + formatAutoRefresh(val));
                    dialog.dismiss();
                    refreshUi();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showMinPushPicker() {
        int curr = prefs.getMinPushIntervalMin();
        int checked = 2;
        for (int i = 0; i < MIN_PUSH_VALUES.length; i++) {
            if (MIN_PUSH_VALUES[i] == curr) {
                checked = i;
                break;
            }
        }
        new AlertDialog.Builder(this)
                .setTitle("设置小组件自动上报最小间隔")
                .setSingleChoiceItems(MIN_PUSH_LABELS, checked, (dialog, which) -> {
                    int val = MIN_PUSH_VALUES[which];
                    prefs.setMinPushIntervalMin(val);
                    BridgeLog.add("自动上报间隔已设为: " + formatMinPush(val));
                    dialog.dismiss();
                    refreshUi();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private static String formatAutoRefresh(int minutes) {
        if (minutes <= 0) return "关闭（跟随小鹏）";
        if (minutes < 60) return "每 " + minutes + " 分钟";
        return "每 " + (minutes / 60) + " 小时";
    }

    private static String formatMinPush(int minutes) {
        if (minutes <= 0) return "有变化即报";
        if (minutes < 60) return minutes + " 分钟";
        return (minutes / 60) + " 小时";
    }

    private void openNotificationListenerSettings() {
        try {
            Intent intent = new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS);
            if (Build.VERSION.SDK_INT >= 30) {
                ComponentName cn = new ComponentName(this, XpengNotificationService.class);
                intent.putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, cn.flattenToString());
            }
            startActivity(intent);
        } catch (Exception exc) {
            Toast.makeText(this, "无法直接打开设置页，请手动搜索“通知使用权”", Toast.LENGTH_LONG).show();
        }
    }

    private void openAppDetailsSettings(String pkg) {
        try {
            Intent intent = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
            intent.setData(Uri.fromParts("package", pkg, null));
            startActivity(intent);
        } catch (Exception exc) {
            Toast.makeText(this, "无法打开应用详情页", Toast.LENGTH_SHORT).show();
        }
    }

    private boolean isNotificationAccessGranted() {
        String flat = Settings.Secure.getString(getContentResolver(), "enabled_notification_listeners");
        if (flat == null || flat.isEmpty()) return false;
        ComponentName cn = new ComponentName(this, XpengNotificationService.class);
        return flat.contains(cn.flattenToString()) || flat.contains(cn.flattenToShortString());
    }

    private void refreshUi() {
        TelemetryData d = manager.getMergedDisplayData();
        tvSoc.setText(d.soc != null ? TelemetryData.cleanNumStr(d.soc) + "%" : "—");
        tvRange.setText(d.rangeKm != null ? TelemetryData.cleanNumStr(d.rangeKm) + " km" : "—");

        StringBuilder stateParts = new StringBuilder();
        if (d.locked != null) stateParts.append(d.locked ? "已落锁" : "已解锁");
        if (d.charging != null && d.charging) {
            if (stateParts.length() > 0) stateParts.append(" · ");
            stateParts.append(d.chargePowerKw != null
                    ? "充电 " + TelemetryData.cleanNumStr(d.chargePowerKw) + " kW"
                    : "充电中");
        }
        tvLock.setText(stateParts.length() > 0 ? stateParts.toString() : "—");

        String timeText = (d.updateLabel != null && !d.updateLabel.isEmpty()) ? d.updateLabel : "—";
        String syncText = manager.getLastSyncBanner();
        tvMetaStatus.setText("小鹏读数：" + timeText + "  |  同步：" + syncText);

        boolean bound = manager.hasBoundWidget();
        tvWidgetState.setText(bound ? "已绑定 · " + manager.getBoundProviderLabel() : "未绑定");
        tvWidgetState.setTextColor(bound ? 0xFF3FB950 : 0xFFD29922);
        btnUnbindWidget.setVisibility(bound ? View.VISIBLE : View.GONE);
        btnBindWidget.setText(bound ? "重新绑定" : "绑定 " + shortLabel(manager.getSelectedProviderLabel()));

        boolean notifyGranted = isNotificationAccessGranted();
        boolean notifyActive = manager.isNotifyListenerConnected();
        if (notifyGranted) {
            tvNotifyState.setText(notifyActive ? "已开启 · 监听中" : "已开启 · 等待系统绑定");
            tvNotifyState.setTextColor(0xFF3FB950);
        } else {
            tvNotifyState.setText("未开启");
            tvNotifyState.setTextColor(0xFFD29922);
        }

        boolean hasToken = prefs.hasToken();
        if (bound && hasToken) {
            tvOverallBadge.setText("就绪");
            tvOverallBadge.setBackgroundResource(R.drawable.bg_badge_ok);
        } else if (!bound) {
            tvOverallBadge.setText("待绑小组件");
            tvOverallBadge.setBackgroundResource(R.drawable.bg_badge_warn);
        } else {
            tvOverallBadge.setText("待填令牌");
            tvOverallBadge.setBackgroundResource(R.drawable.bg_badge_warn);
        }

        tvAutoRefreshVal.setText(formatAutoRefresh(prefs.getAutoRefreshMin()));
        tvMinPushVal.setText(formatMinPush(prefs.getMinPushIntervalMin()));

        manager.attachPreview(widgetPreviewContainer);
    }

    private void refreshLogs() {
        tvLogs.setText(BridgeLog.snapshotText());
    }

    private static String shortLabel(String label) {
        if (label == null) return "小组件";
        if (label.startsWith("4×2 V2")) return "4×2 V2";
        if (label.startsWith("4×2")) return "4×2";
        if (label.startsWith("4×4")) return "4×4";
        if (label.startsWith("2×2")) return "2×2";
        return "小组件";
    }

    private static void applySystemBarInsets(View target) {
        target.setOnApplyWindowInsetsListener((v, insets) -> {
            int left = 0;
            int top = 0;
            int right = 0;
            int bottom = 0;
            if (Build.VERSION.SDK_INT >= 30) {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
                left = bars.left;
                top = bars.top;
                right = bars.right;
                bottom = bars.bottom;
            } else {
                left = insets.getSystemWindowInsetLeft();
                top = insets.getSystemWindowInsetTop();
                right = insets.getSystemWindowInsetRight();
                bottom = insets.getSystemWindowInsetBottom();
            }
            v.setPadding(left, top, right, bottom);
            return insets;
        });
        target.requestApplyInsets();
    }
}
