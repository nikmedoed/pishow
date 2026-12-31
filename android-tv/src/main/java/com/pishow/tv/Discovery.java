package com.pishow.tv;

import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import java.io.IOException;
import java.net.Inet4Address;
import java.net.Proxy;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import org.json.JSONException;
import org.json.JSONObject;

final class Discovery {
    static final int WORKERS = 12;
    final Handler main = new Handler(Looper.getMainLooper());
    final ExecutorService jobs = Executors.newFixedThreadPool(WORKERS);
    final OkHttpClient http = new OkHttpClient.Builder()
            .followRedirects(false).retryOnConnectionFailure(false)
            .callTimeout(2500, TimeUnit.MILLISECONDS).build();
    final OkHttpClient local = http.newBuilder().proxy(Proxy.NO_PROXY)
            .connectTimeout(500, TimeUnit.MILLISECONDS)
            .callTimeout(1200, TimeUnit.MILLISECONDS).build();
    volatile boolean stopped;

    static List<String> network(MainActivity ui) {
        // Android Emulator NAT hides the host LAN. Only accept a private /24 hint there.
        if ("ranchu".equals(Build.HARDWARE) || "goldfish".equals(Build.HARDWARE)) {
            String hint = ui.getIntent().getStringExtra("emulatorLan");
            if (Targets.privatePrefix(hint)) ui.prefs.edit().putString("emulatorLan", hint).apply();
            String saved = ui.prefs.getString("emulatorLan", "");
            if (Targets.privatePrefix(saved)) return Targets.subnet(saved+"0", 24);
        }
        ConnectivityManager cm = ui.getSystemService(ConnectivityManager.class);
        android.net.Network network = cm.getActiveNetwork();
        NetworkCapabilities caps = cm.getNetworkCapabilities(network);
        LinkProperties links = cm.getLinkProperties(network);
        if (links != null && caps != null && (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                || caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) {
            for (LinkAddress link : links.getLinkAddresses()) {
                if (link.getAddress() instanceof Inet4Address && link.getAddress().isSiteLocalAddress())
                    return Targets.subnet(link.getAddress().getHostAddress(), link.getPrefixLength());
            }
        }
        return java.util.Collections.emptyList();
    }

    void cancel() {
        stopped = true;
        http.dispatcher().cancelAll();
        jobs.shutdownNow();
    }

    // Probe without the device ID. Neither request registers a TV or consumes a slide.
    boolean matches(OkHttpClient client, String base) {
        try {
            JSONObject error = read(client, base + "/tv/settings", 400);
            if (error == null || error.length() != 0 || stopped) return false;
            JSONObject health = read(client, base + "/health", 200);
            return health != null && "ok".equals(health.optString("status"));
        } catch (IOException | JSONException | IllegalArgumentException e) {
            return false;
        }
    }

    JSONObject read(OkHttpClient client, String url, int expected) throws IOException, JSONException {
        try (Response response = client.newCall(new Request.Builder().url(url).build()).execute()) {
            if (response.code() != expected) return null;
            return new JSONObject(response.peekBody(512).string());
        }
    }

    void search(List<String> preferred, List<String> hosts, Consumer<String> done) {
        jobs.execute(() -> {
            for (String base : preferred) {
                if (stopped) return;
                if (matches(http, base)) { finish(base,done); return; }
            }
            if (hosts.isEmpty()) { finish(null,done); return; }
            main.post(() -> {
                if (stopped) return;
                AtomicInteger index = new AtomicInteger();
                AtomicInteger workers = new AtomicInteger(WORKERS);
                for (int i=0; i<WORKERS; i++) jobs.execute(() -> {
                    for (int n; !stopped && (n=index.getAndIncrement())<hosts.size(); ) {
                        for (String base : Targets.candidates(hosts.get(n))) {
                            if (stopped) return;
                            if (matches(local,base)) { finish(base,done); return; }
                        }
                    }
                    if (workers.decrementAndGet()==0) finish(null,done);
                });
            });
        });
    }

    void finish(String result, Consumer<String> done) {
        main.post(() -> {
            if (stopped) return;
            cancel();
            done.accept(result);
        });
    }
}
