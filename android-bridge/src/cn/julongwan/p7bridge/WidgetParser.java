package cn.julongwan.p7bridge;

import android.content.Context;
import android.content.pm.PackageManager;
import android.content.res.Resources;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Calendar;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class WidgetParser {
    public static final String XPENG_PACKAGE = "com.xiaopeng.mycarinfo";

    private static final String ID_PLATE = "plate_number";
    private static final String ID_SOC = "charge_soc";
    private static final String ID_RANGE = "odometer_info";
    private static final String ID_CALENDAR = "calender";
    private static final String ID_REFRESH = "widget_refresh";

    private static final Set<String> STATIC_BUTTON_LABELS = new HashSet<>(Arrays.asList(
            "车锁", "车窗", "后备箱", "充电中心", "空调", "闪灯鸣笛", "寻车", "哨兵", "哨兵模式", "km", "KM"
    ));

    private static final Pattern NUMBER_RE = Pattern.compile("(\\d+(?:\\.\\d+)?)");
    private static final Pattern SOC_ANY_RE = Pattern.compile("(\\d{1,3}(?:\\.\\d+)?)\\s*%");
    private static final Pattern RANGE_UNIT_RE = Pattern.compile("(\\d{2,4}(?:\\.\\d+)?)\\s*(?:km|公里)", Pattern.CASE_INSENSITIVE);
    private static final Pattern POWER_RE = Pattern.compile("(\\d{1,3}(?:\\.\\d+)?)\\s*(?:kW|千瓦)", Pattern.CASE_INSENSITIVE);
    private static final Pattern CABIN_TEMP_RE = Pattern.compile(
            "(?:车内|座舱|舱内)温度[^0-9\\-]{0,6}(-?\\d{1,2}(?:\\.\\d+)?)\\s*(?:°C|℃|度)",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern DATE_SLASH_RE = Pattern.compile("(\\d{1,2})/(\\d{1,2})\\s+(\\d{1,2}):(\\d{2})");
    private static final Pattern DATE_CN_RE = Pattern.compile("(\\d{1,2})月(\\d{1,2})日\\s*(\\d{1,2}):(\\d{2})");
    private static final Pattern TIME_ONLY_RE = Pattern.compile("(\\d{1,2}):(\\d{2})");

    public static final class ParsedWidgetResult {
        public final TelemetryData data = new TelemetryData();
        public View refreshView;
        public int textNodeCount;
    }

    private Resources cachedXpengRes;

    public ParsedWidgetResult parse(Context context, View root) {
        ParsedWidgetResult result = new ParsedWidgetResult();
        result.data.source = "widget_bridge";
        if (root == null) {
            return result;
        }
        Resources xpRes = resolveXpengResources(context);
        List<String> extraTexts = new ArrayList<>();
        traverse(root, xpRes, result, extraTexts);
        applyFallbackTexts(result.data, extraTexts);
        return result;
    }

    private Resources resolveXpengResources(Context context) {
        if (cachedXpengRes != null) {
            return cachedXpengRes;
        }
        try {
            cachedXpengRes = context.getPackageManager().getResourcesForApplication(XPENG_PACKAGE);
        } catch (PackageManager.NameNotFoundException ignored) {
            cachedXpengRes = null;
        }
        return cachedXpengRes;
    }

    private static String getEntryName(Resources xpRes, int viewId) {
        if (xpRes == null || viewId == View.NO_ID || viewId <= 0) {
            return "";
        }
        try {
            return xpRes.getResourceEntryName(viewId);
        } catch (Resources.NotFoundException ignored) {
            return "";
        }
    }

    private void traverse(View view, Resources xpRes, ParsedWidgetResult out, List<String> extraTexts) {
        if (view == null) {
            return;
        }
        String entry = getEntryName(xpRes, view.getId());
        // Never read or record license plate view or its children.
        if (ID_PLATE.equals(entry)) {
            return;
        }
        if (ID_REFRESH.equals(entry)) {
            out.refreshView = view;
        }

        if (view instanceof TextView) {
            CharSequence cs = ((TextView) view).getText();
            String text = cs == null ? "" : cs.toString().trim();
            if (!text.isEmpty()) {
                out.textNodeCount++;
                if (ID_SOC.equals(entry)) {
                    Double val = parseNumberInRange(text, 0.0, 100.0);
                    if (val != null) out.data.soc = val;
                } else if (ID_RANGE.equals(entry)) {
                    Double val = parseNumberInRange(text, 0.0, 1200.0);
                    if (val != null) out.data.rangeKm = val;
                } else if (ID_CALENDAR.equals(entry)) {
                    out.data.updateLabel = text;
                    out.data.sampledAtSec = parseCalendarTimestamp(text, System.currentTimeMillis());
                } else if (!STATIC_BUTTON_LABELS.contains(text)) {
                    extraTexts.add(text);
                }
            }
        }

        if (view instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) view;
            for (int i = 0; i < vg.getChildCount(); i++) {
                traverse(vg.getChildAt(i), xpRes, out, extraTexts);
            }
        }
    }

    private static void applyFallbackTexts(TelemetryData data, List<String> extraTexts) {
        if (extraTexts.isEmpty()) {
            return;
        }
        StringBuilder joined = new StringBuilder();
        for (String t : extraTexts) {
            if (joined.length() > 0) joined.append(' ');
            joined.append(t);
        }
        String combined = joined.toString();

        if (data.soc == null) {
            Matcher m = SOC_ANY_RE.matcher(combined);
            while (m.find()) {
                int start = Math.max(0, m.start() - 6);
                int end = Math.min(combined.length(), m.end() + 6);
                String window = combined.substring(start, end);
                if (window.contains("上限") || window.contains("限制") || window.contains("限值")) {
                    continue;
                }
                Double val = parseNumberInRange(m.group(1), 0.0, 100.0);
                if (val != null) {
                    data.soc = val;
                    break;
                }
            }
        }

        if (data.rangeKm == null) {
            Matcher m = RANGE_UNIT_RE.matcher(combined);
            if (m.find()) {
                Double val = parseNumberInRange(m.group(1), 0.0, 1200.0);
                if (val != null) data.rangeKm = val;
            }
        }

        Matcher pm = POWER_RE.matcher(combined);
        if (pm.find()) {
            Double val = parseNumberInRange(pm.group(1), 0.0, 600.0);
            if (val != null) data.chargePowerKw = val;
        }

        if (combined.contains("正在充电") || combined.contains("充电中") || combined.contains("快充中") || combined.contains("慢充中")) {
            data.charging = true;
        } else if (combined.contains("充电完成") || combined.contains("已充满") || combined.contains("停止充电") || combined.contains("未充电")) {
            data.charging = false;
        }

        if (combined.contains("已锁车") || combined.contains("已落锁") || combined.contains("车辆已锁") || combined.contains("已上锁")) {
            data.locked = true;
        } else if (combined.contains("已解锁") || combined.contains("未落锁") || combined.contains("车辆已解锁") || combined.contains("车辆未锁")) {
            data.locked = false;
        }

        if (combined.contains("空调已开启") || combined.contains("空调已打开") || combined.contains("极速降温已开启") || combined.contains("极速升温已开启")) {
            data.acOn = true;
        } else if (combined.contains("空调已关闭") || combined.contains("极速降温已关闭") || combined.contains("极速升温已关闭")) {
            data.acOn = false;
        }

        Matcher tm = CABIN_TEMP_RE.matcher(combined);
        if (tm.find()) {
            Double val = parseNumberInRange(tm.group(1), -30.0, 80.0);
            if (val != null) data.cabinTemp = val;
        }
    }

    private static Double parseNumberInRange(String raw, double lo, double hi) {
        if (raw == null) return null;
        Matcher m = NUMBER_RE.matcher(raw);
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

    public static Long parseCalendarTimestamp(String label, long nowMs) {
        if (label == null || label.trim().isEmpty()) {
            return null;
        }
        String text = label.trim();
        if (text.contains("刚刚")) {
            return nowMs / 1000L;
        }

        Calendar nowCal = Calendar.getInstance();
        nowCal.setTimeInMillis(nowMs);

        if (text.contains("今天")) {
            Matcher tm = TIME_ONLY_RE.matcher(text);
            if (tm.find()) {
                return buildCalSec(
                        nowCal.get(Calendar.YEAR),
                        nowCal.get(Calendar.MONTH) + 1,
                        nowCal.get(Calendar.DAY_OF_MONTH),
                        Integer.parseInt(tm.group(1)),
                        Integer.parseInt(tm.group(2)),
                        nowMs
                );
            }
        }

        Matcher dm = DATE_SLASH_RE.matcher(text);
        if (!dm.find()) {
            dm = DATE_CN_RE.matcher(text);
            if (!dm.find()) {
                return null;
            }
        }
        try {
            int month = Integer.parseInt(dm.group(1));
            int day = Integer.parseInt(dm.group(2));
            int hour = Integer.parseInt(dm.group(3));
            int minute = Integer.parseInt(dm.group(4));
            return buildCalSec(nowCal.get(Calendar.YEAR), month, day, hour, minute, nowMs);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    private static Long buildCalSec(int year, int month, int day, int hour, int minute, long nowMs) {
        if (month < 1 || month > 12 || day < 1 || day > 31 || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
            return null;
        }
        Calendar c = Calendar.getInstance();
        c.clear();
        c.set(year, month - 1, day, hour, minute, 0);
        long ms = c.getTimeInMillis();
        // Handle year rollover (e.g., Dec 31 widget timestamp read on Jan 1).
        if (ms - nowMs > 48L * 3600_000L) {
            c.set(Calendar.YEAR, year - 1);
            ms = c.getTimeInMillis();
        }
        return ms > 0 ? ms / 1000L : null;
    }
}
