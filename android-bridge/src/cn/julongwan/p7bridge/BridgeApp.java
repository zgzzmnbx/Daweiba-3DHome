package cn.julongwan.p7bridge;

import android.app.Application;

public final class BridgeApp extends Application {
    @Override
    public void onCreate() {
        super.onCreate();
        WidgetBridgeManager.getInstance(this).ensureListening();
        BridgeLog.add("桥接引擎已就绪");
    }
}
