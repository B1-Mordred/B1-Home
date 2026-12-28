package de.b1home.terminal;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;

import java.net.InetAddress;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** A discovery response is only a hint. The embedded CA and the HTTPS host must still match. */
final class Site {
    static boolean privateAddress(String host) {
        if (host == null || !host.matches("(0|[1-9][0-9]{0,2})(\\.(0|[1-9][0-9]{0,2})){3}")) return false;
        String[] parts = host.split("\\.");
        for (String part : parts) if (Integer.parseInt(part) > 255) return false;
        int a = Integer.parseInt(parts[0]), b = Integer.parseInt(parts[1]);
        return a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168);
    }

    static boolean matches(String instance) {
        return instance != null && Station.HOST.equalsIgnoreCase(instance + ".local");
    }

    static String resolved(String name, int port, InetAddress address) {
        if (!matches(name) || port != 8843 || address == null) return null;
        String ip = address.getHostAddress();
        return privateAddress(ip) ? ip : null;
    }

    static String origin(String host) {
        if (!Station.HOST.equals(host) && !privateAddress(host)) throw new IllegalArgumentException();
        return "https://" + host + ":8843";
    }

    static boolean local(String scheme, String authority, String origin) {
        return "https".equals(scheme) && origin.equals("https://" + authority);
    }

    static boolean image(String scheme, String type) {
        return "content".equals(scheme) && ("image/jpeg".equals(type) || "image/png".equals(type));
    }
}

/** Only the most recent navigation may complete, even on a reload of the same URL. */
final class Navigation {
    private int generation;
    private boolean ready;

    void reset() {
        generation++;
        ready = false;
    }

    int id() { return generation; }
    boolean ready() { return ready; }
    boolean pending(int id) { return generation == id && !ready; }
    void complete() { ready = true; }
}

public final class Terminal extends Activity {
    private static final String ADDRESS = "address:" + Station.HOST;
    private static final int TIMEOUT = 15000;
    private static final int RETRY = 8000;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private ScrollView search;
    private ProgressBar progress;
    private TextView status, address;
    private WebView web;
    private final Navigation navigation = new Navigation();
    private boolean foreground, closed, resolving, triedIP, waitingForIP;
    private String selected, discovered;
    private PermissionRequest mic;
    private ValueCallback<Uri[]> picker;
    private int micCode, pickerCode, serial;
    private NsdManager nsd;
    private NsdManager.DiscoveryListener discovery;
    private final Runnable reconnect = this::discover;
    private final Runnable timeout = () -> unavailable("Zeitüberschreitung beim Verbindungsaufbau.");
    private final Runnable useIP = () -> {
        if (!waitingForIP || !foreground || closed) return;
        waitingForIP = false;
        connect(discovered != null ? discovered : Station.FALLBACK);
    };

    private void stopDiscovery() {
        ui.removeCallbacks(useIP);
        waitingForIP = false;
        NsdManager.DiscoveryListener old = discovery;
        discovery = null;
        if (old != null) {
            try { nsd.stopServiceDiscovery(old); } catch (RuntimeException ignored) {}
        }
    }

    private void cancelInputs() {
        PermissionRequest pending = mic;
        ValueCallback<Uri[]> choice = picker;
        mic = null;
        picker = null;
        if (pending != null) pending.deny();
        if (choice != null) choice.onReceiveValue(null);
    }

    private void discard() {
        ui.removeCallbacks(timeout);
        navigation.reset();
        WebView old = web;
        web = null;
        cancelInputs();
        if (old != null) {
            root.removeView(old);
            old.destroy();
        }
    }

    private void retry(String message) {
        stopDiscovery();
        discard();
        if (!foreground || closed) return;
        progress.setVisibility(View.GONE);
        search.setVisibility(View.VISIBLE);
        status.setText(message + "\nNeuer Versuch in 8 Sekunden.");
        ui.removeCallbacks(reconnect);
        ui.postDelayed(reconnect, RETRY);
    }

    private void unavailable(String message) {
        if (!foreground || closed) return;
        // Never change a remembered origin automatically. Cookies and grants belong to it.
        if (selected == null && !triedIP && !navigation.ready()) {
            triedIP = true;
            discard();
            waitingForIP = true;
            status.setText("Suche die lokale Adresse von B1 …");
            ui.postDelayed(useIP, discovered == null && discovery != null ? 2800 : 0);
        } else retry(message);
    }

    private void discover() {
        if (!foreground || closed) return;
        stopDiscovery();
        ui.removeCallbacks(reconnect);
        discovered = null;
        resolving = false;
        triedIP = false;
        if (nsd != null) {
            discovery = new NsdManager.DiscoveryListener() {
                public void onDiscoveryStarted(String type) {}
                public void onDiscoveryStopped(String type) {}
                public void onStartDiscoveryFailed(String type, int error) {}
                public void onStopDiscoveryFailed(String type, int error) {}
                public void onServiceLost(NsdServiceInfo info) {}
                public void onServiceFound(NsdServiceInfo info) {
                    if (!Site.matches(info.getServiceName())) return;
                    ui.post(() -> {
                        if (discovery == this && !resolving) resolve(this, info);
                    });
                }
            };
            try { nsd.discoverServices("_b1-jarvis._tcp.", NsdManager.PROTOCOL_DNS_SD, discovery); }
            catch (RuntimeException unavailable) { stopDiscovery(); }
        }
        connect(selected != null ? selected : Station.HOST);
    }

    // The two-argument API also works on Android 9. Ignore results from earlier attempts.
    @SuppressWarnings("deprecation")
    private void resolve(NsdManager.DiscoveryListener owner, NsdServiceInfo info) {
        resolving = true;
        try {
            nsd.resolveService(info, new NsdManager.ResolveListener() {
                public void onResolveFailed(NsdServiceInfo service, int code) {
                    ui.post(() -> { if (owner == discovery) resolving = false; });
                }
                public void onServiceResolved(NsdServiceInfo service) {
                    String ip = Site.resolved(service.getServiceName(), service.getPort(), service.getHost());
                    ui.post(() -> {
                        if (owner != discovery || !foreground) return;
                        resolving = false;
                        if (ip != null) {
                            discovered = ip;
                            if (waitingForIP) useIP.run();
                        }
                    });
                }
            });
        } catch (RuntimeException unavailable) { resolving = false; }
    }

    private TextView text(LinearLayout box, int size, int color) {
        TextView view = new TextView(this);
        view.setTextColor(color);
        view.setTextSize(size);
        view.setGravity(Gravity.CENTER);
        view.setPadding(0, dp(7), 0, dp(7));
        box.addView(view);
        return view;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void createSearch() {
        nsd = (NsdManager)getSystemService(NSD_SERVICE);
        root = new FrameLayout(this);
        search = new ScrollView(this);
        search.setClickable(true);
        search.setFillViewport(true);
        search.setBackgroundColor(Color.rgb(4,16,31));
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setPadding(dp(20),dp(40),dp(20),dp(40));
        TextView brand = text(box, 28, Color.WHITE);
        brand.setText("J A R V I S");
        text(box, 15, Color.rgb(134,228,255)).setText("Raumterminal   ·   Lokales Netz");
        progress = new ProgressBar(this);
        box.addView(progress,dp(38),dp(38));
        status = text(box, 18, Color.WHITE);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        address = text(box, 14, Color.rgb(170,208,227));
        Button again = new Button(this);
        again.setText("Jetzt erneut verbinden");
        again.setOnClickListener(v -> discover());
        box.addView(again);
        Button manual = new Button(this);
        manual.setText("Adresse wählen");
        manual.setOnClickListener(v -> choose());
        box.addView(manual);
        search.addView(box);
        root.addView(search);
        setContentView(root);
    }

    private void choose() {
        List<String> options = new ArrayList<>();
        options.add(Station.HOST);
        if (discovered != null) options.add(discovered);
        if (!options.contains(Station.FALLBACK)) options.add(Station.FALLBACK);
        if (selected != null && !options.contains(selected)) options.add(selected);
        new AlertDialog.Builder(this).setTitle("Dieser B1 · HTTPS 8843")
            .setItems(options.toArray(new String[0]), (dialog, i) -> {
                selected = options.get(i);
                discover();
            }).setNegativeButton("Abbrechen", null).show();
    }

    private void fullscreen() {
        getWindow().getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION |
            View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_STABLE |
            View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
    }

    private static boolean local(Uri u, String origin) {
        return u != null && Site.local(u.getScheme(), u.getEncodedAuthority(), origin);
    }

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        fullscreen();
        String previous = getPreferences(MODE_PRIVATE).getString(ADDRESS, null);
        if (Station.HOST.equals(previous) || Site.privateAddress(previous)) selected = previous;
        createSearch();
    }

    private void connect(String host) {
        discard();
        String origin = Site.origin(host);
        String url = origin + "/";
        progress.setVisibility(View.VISIBLE);
        status.setText(host.equals(Station.HOST) ? "Suche B1 im lokalen Netz …" : "Verbinde mit B1 …");
        address.setText(host + "   ·   8843");
        search.setVisibility(View.VISIBLE);
        try {
            web = new WebView(this);
        } catch (RuntimeException missing) {
            retry("Android System WebView aktivieren oder aktualisieren.");
            return;
        }
        // Each attempt owns its own callbacks, including delayed error pages and file results.
        WebView page = web;
        root.addView(page, 0);
        WebSettings settings = page.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        CookieManager.getInstance().setAcceptThirdPartyCookies(page, false);
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) {
                return !url.equals(r.getUrl().toString());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
                if (local(r.getUrl(), origin)) return null;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked",
                        Collections.emptyMap(), null);
            }
            @Override public void onPageStarted(WebView w, String target, android.graphics.Bitmap icon) {
                if (w != web) return;
                navigation.reset();
                cancelInputs();
                ui.removeCallbacks(timeout);
                ui.postDelayed(timeout, TIMEOUT);
            }
            @Override public void onReceivedError(WebView w, WebResourceRequest r, WebResourceError error) {
                if (w != web || !r.isForMainFrame()) return;
                switch (error.getErrorCode()) {
                    case ERROR_HOST_LOOKUP:
                    case ERROR_CONNECT:
                    case ERROR_TIMEOUT:
                        unavailable("B1 nicht erreichbar. WLAN und Terminaldienst prüfen.");
                        break;
                    case ERROR_FAILED_SSL_HANDSHAKE:
                        retry("TLS-Prüfung fehlgeschlagen.");
                        break;
                    default:
                        retry("Terminalseite konnte nicht geladen werden.");
                }
            }
            @Override public void onReceivedSslError(WebView w, SslErrorHandler h,
                                                      android.net.http.SslError error) {
                h.cancel();
                if (w == web) retry("Zertifikat nicht bestätigt. B1 und Uhrzeit prüfen.");
            }
            @Override public void onReceivedHttpError(WebView w, WebResourceRequest r, WebResourceResponse error) {
                if (w == web && r.isForMainFrame()) retry("Terminaldienst nicht bereit.");
            }
            @Override public boolean onRenderProcessGone(WebView w, RenderProcessGoneDetail detail) {
                if (w == web) retry("Android hat die Ansicht beendet.");
                return true;
            }
            @Override public void onPageFinished(WebView w, String target) {
                if (w != web || !url.equals(target) || navigation.ready()) return;
                int id = navigation.id();
                // A browser error page or the offline placeholder can also fire onPageFinished.
                w.evaluateJavascript("!!(window.stationUI && document.getElementById('pair')?.onclick)", value -> {
                    if (w != web || !navigation.pending(id) || !url.equals(w.getUrl()) || !foreground) return;
                    if (!"true".equals(value)) {
                        retry("Oberfläche unvollständig. Verbindung und System WebView prüfen.");
                        return;
                    }
                    ui.removeCallbacks(timeout);
                    stopDiscovery();
                    navigation.complete();
                    selected = host;
                    getPreferences(MODE_PRIVATE).edit().putString(ADDRESS, host).apply();
                    search.setVisibility(View.GONE);
                    CookieManager.getInstance().flush();
                    checkMicrophone();
                });
            }
        });
        page.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) {
                String[] types = request.getResources();
                if (page != web || !foreground || !url.equals(page.getUrl()) ||
                        mic != null || !local(request.getOrigin(), origin) || types.length != 1 ||
                        !PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(types[0])) {
                    request.deny();
                } else {
                    mic = request;
                    micCode = 0;
                    checkMicrophone();
                }
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request) {
                if (mic == request) mic = null;
            }
            @Override public boolean onShowFileChooser(WebView w, ValueCallback<Uri[]> result,
                    FileChooserParams params) {
                if (w != web || !navigation.ready() || !foreground || picker != null || !url.equals(w.getUrl()) ||
                        params.getMode() != FileChooserParams.MODE_OPEN) return false;
                Intent choose = new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("image/*")
                    .putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"image/jpeg", "image/png"})
                    .addCategory(Intent.CATEGORY_OPENABLE);
                picker = result;
                pickerCode = nextCode();
                try {
                    startActivityForResult(choose, pickerCode);
                } catch (ActivityNotFoundException | SecurityException unavailable) {
                    picker = null;
                    result.onReceiveValue(null);
                }
                return true;
            }
        });
        ui.postDelayed(timeout, TIMEOUT);
        page.loadUrl(url);
    }

    private int nextCode() {
        serial = serial % 65534 + 1;
        return serial;
    }

    private boolean current() {
        return navigation.ready() && !closed && web != null && (Site.origin(selected) + "/").equals(web.getUrl());
    }

    private void checkMicrophone() {
        if (mic == null || !foreground || !current() || micCode != 0) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            PermissionRequest pending = mic;
            mic = null;
            if (local(pending.getOrigin(), Site.origin(selected)))
                pending.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
            else pending.deny();
        } else {
            micCode = nextCode();
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, micCode);
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] grants) {
        super.onRequestPermissionsResult(code, names, grants);
        if (code != micCode || code == 0 || mic == null) return;
        if (current() && names.length == 1 && Manifest.permission.RECORD_AUDIO.equals(names[0]) &&
                grants.length == 1 && grants[0] == PackageManager.PERMISSION_GRANTED &&
                checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            micCode = 0;
            checkMicrophone();
        } else {
            PermissionRequest pending = mic;
            mic = null;
            pending.deny();
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != pickerCode || picker == null) return;
        ValueCallback<Uri[]> callback = picker;
        picker = null;
        Uri uri = current() && result == RESULT_OK && data != null && data.getClipData() == null
                ? data.getData() : null;
        boolean accepted = false;
        try {
            if (uri != null && "content".equals(uri.getScheme()) && uri.getAuthority() != null)
                accepted = Site.image(uri.getScheme(), getContentResolver().getType(uri));
        } catch (RuntimeException inaccessible) {
            // Provider disappeared or revoked the grant.
        }
        callback.onReceiveValue(accepted ? new Uri[]{uri} : null);
    }

    @Override public void onBackPressed() {
        if (!navigation.ready()) { super.onBackPressed(); return; }
        new AlertDialog.Builder(this).setTitle("JARVIS Terminal")
            .setMessage(selected + "\nBei einem Adresswechsel kann eine neue Kopplung nötig sein.")
            .setPositiveButton("Neu verbinden", (d, i) -> discover())
            .setNeutralButton("Adresse wählen", (d, i) -> choose())
            .setNegativeButton("Zurück", null).show();
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) fullscreen();
    }

    @Override protected void onResume() {
        super.onResume();
        foreground = true;
        if (web == null) discover();
        else {
            web.setVisibility(View.VISIBLE);
            web.onResume();
            checkMicrophone();
        }
    }

    @Override protected void onPause() {
        foreground = false;
        ui.removeCallbacks(reconnect);
        stopDiscovery();
        if (!navigation.ready()) discard();
        if (web != null) {
            web.setVisibility(View.INVISIBLE);
            web.onPause();
            CookieManager.getInstance().flush();
        }
        super.onPause();
    }

    @Override protected void onDestroy() {
        closed = true;
        ui.removeCallbacksAndMessages(null);
        stopDiscovery();
        discard();
        super.onDestroy();
    }
}
