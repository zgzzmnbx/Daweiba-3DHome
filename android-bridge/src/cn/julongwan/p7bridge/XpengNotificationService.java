package cn.julongwan.p7bridge;

import android.app.Notification;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class XpengNotificationService extends NotificationListenerService {
    private static final String XPENG_PKG = WidgetParser.XPENG_PACKAGE;

    private static final Pattern SOC_RE = Pattern.compile("(?:电量|SOC|充至|剩余电量)[^0-9]{0,6}(\\d{1,3}(?:\\.\\d+)?)\\s*%", Pattern.CASE_INSENSITIVE);
    private static final Pattern RANGE_RE = Pattern.compile("(?:续航|里程|可行驶)[^0-9]{0,6}(\\d{1,4}(?:\\.\\d+)?)\\s*(?:km|公里)?", Pattern.CASE_INSENSITIVE);
    private static final Pattern RANGE_UNIT_RE = Pattern.compile("(\\d{2,4}(?:\\.\\d+)?)\\s*(?:km|公里)", Pattern.CASE_INSENSITIVE);
    private static final Pattern POWER_RE = Pattern.compile("(\\d{1,3}(?:\\.\\d+)?)\\s*(?:kW|千瓦)", Pattern.CASE_INSENSITIVE);
    private static final Pattern CABIN_TEMP_RE = Pattern.compile("(?:车内|座舱|舱内)温度[^0-9\\-]{0,6}(-?\\d{1,2}(?:\\.\\d+)?)\\s*(?:°C|℃|度)", Pattern.CASE_INSENSITIVE);

    @Override
    public void onListenerConnected() {
        super.onListenerConnected();
        WidgetBridgeManager mgr = WidgetBridgeManager.getInstance(this);
        mgr.setNotifyListenerConnected(true);
        mgr.ensureListening();
        BridgeLog.add("通知监听服务已连接 (仅限 com.xiaopeng.mycarinfo)");
        scanActiveXpengNotifications();
    }

    @Override
    public void onListenerDisconnected() {
        super.onListenerDisconnected();
        WidgetBridgeManager.getInstance(this).setNotifyListenerConnected(false);
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (sbn == null || !XPENG_PKG.equals(sbn.getPackageName())) {
            return;
        }
        processXpengNotification(sbn);
    }

    private void scanActiveXpengNotifications() {
        try {
            StatusBarNotification[] active = getActiveNotifications();
            if (active == null) return;
            for (StatusBarNotification sbn : active) {
                if (sbn != null && XPENG_PKG.equals(sbn.getPackageName())) {
                    processXpengNotification(sbn);
                }
            }
        } catch (Exception exc) {
            BridgeLog.add("读取小鹏活跃通知异常: " + exc.getMessage());
        }
    }

    private void processXpengNotification(StatusBarNotification sbn) {
        Notification notification = sbn.getNotification();
        if (notification == null) return;

        String channelId = notification.getChannelId();
        if (isIgnoredChannel(channelId)) {
            return;
        }

        Bundle extras = notification.extras;
        if (extras == null) return;
        String title = safeStr(extras.getCharSequence(Notification.EXTRA_TITLE));
        String text = safeStr(extras.getCharSequence(Notification.EXTRA_TEXT));
        String bigText = safeStr(extras.getCharSequence(Notification.EXTRA_BIG_TEXT));
        String body = bigText.length() > text.length() ? bigText : text;

        String combined;
        if (!title.isEmpty() && !body.isEmpty() && !body.contains(title)) {
            combined = title + "：" + body;
        } else {
            combined = !body.isEmpty() ? body : title;
        }
        if (combined.isEmpty()) {
            return;
        }

        Boolean locked = parseLocked(combined);
        Boolean charging = parseCharging(combined);
        Double powerKw = parseMatchDouble(POWER_RE, combined, 0.0, 600.0);
        Boolean acOn = parseAc(combined);
        Double cabinTemp = parseMatchDouble(CABIN_TEMP_RE, combined, -30.0, 80.0);
        Double soc = parseMatchDouble(SOC_RE, combined, 0.0, 100.0);
        Double rangeKm = parseMatchDouble(RANGE_RE, combined, 0.0, 1200.0);
        if (rangeKm == null) {
            rangeKm = parseMatchDouble(RANGE_UNIT_RE, combined, 0.0, 1200.0);
        }

        long eventTimeMs = "BLEService".equals(channelId) ? System.currentTimeMillis() : sbn.getPostTime();
        WidgetBridgeManager.getInstance(this).handleNotificationCandidate(
                channelId,
                combined,
                locked,
                charging,
                powerKw,
                acOn,
                cabinTemp,
                soc,
                rangeKm,
                eventTimeMs
        );
    }

    private static boolean isIgnoredChannel(String channelId) {
        if (channelId == null) return false;
        return "VPushChannel_0".equals(channelId)
                || "xp_im_message".equals(channelId)
                || channelId.startsWith("nim_message_channel");
    }

    private static Boolean parseLocked(String s) {
        if (containsAny(s, "已锁车", "已落锁", "车门已锁", "车辆已锁", "已上锁")) return Boolean.TRUE;
        if (containsAny(s, "已解锁", "未落锁", "车门未锁", "车辆已解锁", "车辆未锁", "未锁车")) return Boolean.FALSE;
        return null;
    }

    private static Boolean parseCharging(String s) {
        if (containsAny(s, "充电完成", "已充满", "停止充电", "拔枪", "充电结束")) return Boolean.FALSE;
        if (containsAny(s, "正在充电", "充电中", "开始充电")) return Boolean.TRUE;
        return null;
    }

    private static Boolean parseAc(String s) {
        if (containsAny(s, "空调已开启", "空调已打开", "极速降温已开启", "极速升温已开启", "驻车空调已开启")) return Boolean.TRUE;
        if (containsAny(s, "空调已关闭", "极速降温已关闭", "极速升温已关闭", "驻车空调已关闭")) return Boolean.FALSE;
        return null;
    }

    private static boolean containsAny(String haystack, String... needles) {
        for (String n : needles) {
            if (haystack.contains(n)) return true;
        }
        return false;
    }

    private static Double parseMatchDouble(Pattern p, String text, double lo, double hi) {
        Matcher m = p.matcher(text);
        if (!m.find()) return null;
        try {
            double v = Double.parseDouble(m.group(1));
            if (Double.isFinite(v) && v >= lo && v <= hi) {
                return Math.round(v * 10.0) / 10.0;
            }
        } catch (NumberFormatException ignored) {
            return null;
        }
        return null;
    }

    private static String safeStr(CharSequence cs) {
        return cs == null ? "" : cs.toString().trim();
    }
}
