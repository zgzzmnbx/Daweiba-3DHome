package cn.julongwan.p7bridge;

import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.Date;
import java.util.Deque;
import java.util.Locale;

public final class BridgeLog {
    private static final String TAG = "JlwP7Bridge";
    private static final int MAX_ENTRIES = 18;
    private static final Deque<String> entries = new ArrayDeque<>();
    private static final Handler mainHandler = new Handler(Looper.getMainLooper());
    private static Listener listener;

    public interface Listener {
        void onLogUpdated();
    }

    private BridgeLog() {}

    public static synchronized void setListener(Listener l) {
        listener = l;
    }

    public static void add(String message) {
        if (message == null || message.trim().isEmpty()) {
            return;
        }
        String stamp = new SimpleDateFormat("HH:mm:ss", Locale.CHINA).format(new Date());
        String line = "[" + stamp + "] " + message.trim();
        Log.d(TAG, line);
        final Listener currentListener;
        synchronized (BridgeLog.class) {
            entries.addFirst(line);
            while (entries.size() > MAX_ENTRIES) {
                entries.removeLast();
            }
            currentListener = listener;
        }
        if (currentListener != null) {
            mainHandler.post(currentListener::onLogUpdated);
        }
    }

    public static synchronized String snapshotText() {
        if (entries.isEmpty()) {
            return "暂无日志";
        }
        StringBuilder sb = new StringBuilder();
        for (String line : entries) {
            if (sb.length() > 0) {
                sb.append('\n');
            }
            sb.append(line);
        }
        return sb.toString();
    }
}
