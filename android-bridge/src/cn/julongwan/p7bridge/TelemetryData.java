package cn.julongwan.p7bridge;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.Locale;

public final class TelemetryData {
    public Double soc;
    public Double rangeKm;
    public Boolean charging;
    public Double chargePowerKw;
    public Boolean locked;
    public Double cabinTemp;
    public Boolean acOn;
    public String updateLabel = "";
    public Long sampledAtSec;
    public String rawText = "";
    public String note = "";
    public String source = "widget_bridge";

    public boolean hasEffectiveReading() {
        return soc != null
                || rangeKm != null
                || charging != null
                || chargePowerKw != null
                || locked != null
                || cabinTemp != null
                || acOn != null;
    }

    public TelemetryData copy() {
        TelemetryData d = new TelemetryData();
        d.soc = this.soc;
        d.rangeKm = this.rangeKm;
        d.charging = this.charging;
        d.chargePowerKw = this.chargePowerKw;
        d.locked = this.locked;
        d.cabinTemp = this.cabinTemp;
        d.acOn = this.acOn;
        d.updateLabel = this.updateLabel;
        d.sampledAtSec = this.sampledAtSec;
        d.rawText = this.rawText;
        d.note = this.note;
        d.source = this.source;
        return d;
    }

    public JSONObject toJson() throws JSONException {
        JSONObject obj = new JSONObject();
        if (soc != null) obj.put("soc", cleanNum(soc));
        if (rangeKm != null) obj.put("range_km", cleanNum(rangeKm));
        if (charging != null) obj.put("charging", charging);
        if (chargePowerKw != null) obj.put("charge_power_kw", cleanNum(chargePowerKw));
        if (locked != null) obj.put("locked", locked);
        if (cabinTemp != null) obj.put("cabin_temp", cleanNum(cabinTemp));
        if (acOn != null) obj.put("ac_on", acOn);
        if (rawText != null && !rawText.trim().isEmpty()) {
            obj.put("text", trimMax(rawText.trim(), 200));
        }
        if (note != null && !note.trim().isEmpty()) {
            obj.put("note", trimMax(note.trim(), 120));
        }
        if (source != null && !source.trim().isEmpty()) {
            obj.put("source", source.trim());
        }
        if (sampledAtSec != null && sampledAtSec > 0L) {
            obj.put("sampled_at", sampledAtSec);
        }
        return obj;
    }

    public String fingerprint() {
        return String.format(
                Locale.US,
                "s=%s|r=%s|c=%s|p=%s|l=%s|t=%s|a=%s|u=%s|ts=%s|src=%s",
                soc,
                rangeKm,
                charging,
                chargePowerKw,
                locked,
                cabinTemp,
                acOn,
                updateLabel,
                sampledAtSec,
                source
        );
    }

    public String formatShortSummary() {
        StringBuilder sb = new StringBuilder();
        if (soc != null) sb.append(cleanNumStr(soc)).append('%');
        if (rangeKm != null) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(cleanNumStr(rangeKm)).append(" km");
        }
        if (locked != null) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(locked ? "已锁" : "已解锁");
        }
        if (charging != null && charging) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append(chargePowerKw != null ? "充电 " + cleanNumStr(chargePowerKw) + " kW" : "充电中");
        }
        return sb.length() == 0 ? "暂无读数" : sb.toString();
    }

    private static Number cleanNum(double val) {
        double rounded = Math.round(val * 10.0) / 10.0;
        if (Math.abs(rounded - Math.rint(rounded)) < 1e-6) {
            return Math.round(rounded);
        }
        return rounded;
    }

    public static String cleanNumStr(Double val) {
        if (val == null) return "—";
        Number n = cleanNum(val);
        return String.valueOf(n);
    }

    private static String trimMax(String text, int maxLen) {
        if (text.length() <= maxLen) return text;
        return text.substring(0, maxLen);
    }
}
