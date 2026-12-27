package de.b1home.terminal;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.graphics.Color;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.webkit.*;
import java.util.Collections;

public final class Terminal extends Activity {
    private WebView web;
    private PermissionRequest mic;
    private ValueCallback<Uri[]> picker;
    private volatile String origin = Station.ORIGIN;
    private LinearLayout search;
    private TextView status;
    private boolean closed, loading;
    private NsdManager nsd;
    private NsdManager.DiscoveryListener discovery;
    private final Runnable reconnect = this::discover;
    private final Runnable direct = this::connect;

    private void stopDiscovery() {
        web.removeCallbacks(direct);
        if (discovery != null) {
            try { nsd.stopServiceDiscovery(discovery); } catch (RuntimeException ignored) {}
            discovery = null;
        }
    }

    private void connect() {
        if (closed || loading) return;
        stopDiscovery();
        loading = true;
        web.loadUrl(origin + "/");
    }

    private void retry(String message) {
        if (closed) return;
        loading = false;
        search.setVisibility(View.VISIBLE);
        status.setText(message);
        web.removeCallbacks(reconnect);
        web.postDelayed(reconnect, 8000);
    }

    private void discover() {
        if (closed) return;
        stopDiscovery();
        web.removeCallbacks(reconnect);
        search.setVisibility(View.VISIBLE);
        status.setText("J A R V I S   ·   Suche im lokalen Netz");
        loading = false;
        // The signed APK belongs to one site. Ignore other JARVIS installations.
        if (!Station.ORIGIN.equals(origin) || nsd == null) { connect(); return; }
        web.postDelayed(direct, 2800);
        discovery = new NsdManager.DiscoveryListener() {
            public void onDiscoveryStarted(String type) {}
            public void onDiscoveryStopped(String type) {}
            public void onStartDiscoveryFailed(String type, int error) {}
            public void onStopDiscoveryFailed(String type, int error) {}
            public void onServiceLost(NsdServiceInfo info) {}
            public void onServiceFound(NsdServiceInfo info) {
                if (!(info.getServiceName()+".local").equalsIgnoreCase(Station.HOST)) return;
                runOnUiThread(() -> {
                    if (discovery == this && !closed) connect();
                });
            }
        };
        try { nsd.discoverServices("_b1-jarvis._tcp.", NsdManager.PROTOCOL_DNS_SD, discovery); }
        catch (RuntimeException unavailable) { stopDiscovery(); connect(); }
    }

    private void createSearch() {
        nsd = (NsdManager)getSystemService(NSD_SERVICE);
        FrameLayout root = new FrameLayout(this);
        root.addView(web);
        search = new LinearLayout(this);
        search.setOrientation(LinearLayout.VERTICAL);
        search.setGravity(Gravity.CENTER);
        search.setBackgroundColor(Color.rgb(4,16,31));
        search.setClickable(true);
        search.addView(new ProgressBar(this));
        status = new TextView(this);
        status.setTextColor(Color.rgb(134,228,255));
        status.setGravity(Gravity.CENTER);
        status.setPadding(20,40,20,40);
        search.addView(status);
        Button manual = new Button(this);
        manual.setText("Adresse wählen");
        manual.setOnClickListener(v -> {
            String[] options = {Station.HOST, Station.FALLBACK};
            new AlertDialog.Builder(this).setTitle("Dieser B1").setItems(options,(dialog,i) -> {
                web.stopLoading();
                origin = "https://" + options[i] + ":8843";
                discover();
            }).show();
        });
        search.addView(manual);
        root.addView(search);
        setContentView(root);
    }

    private void fullscreen() {
        getWindow().getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION |
            View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_STABLE |
            View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
    }

    private boolean local(Uri u) {
        return "https".equals(u.getScheme()) && origin.equals("https://" + u.getEncodedAuthority());
    }

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        fullscreen();
        web = new WebView(this);
        createSearch();
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) {
                return !local(r.getUrl());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
                if (local(r.getUrl())) return null;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked",
                        Collections.emptyMap(), null);
            }
            @Override public void onReceivedError(WebView w, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame() && r.getUrl().toString().equals(origin + "/"))
                    retry("B1 nicht erreichbar · Erneuter Versuch in 8 Sekunden");
            }
            @Override public void onReceivedSslError(WebView w, SslErrorHandler h,
                                                      android.net.http.SslError error) {
                h.cancel();
                retry("Zertifikat nicht bestätigt · B1 und Uhrzeit prüfen");
            }
            @Override public void onReceivedHttpError(WebView w, WebResourceRequest r, WebResourceResponse error) {
                if (r.isForMainFrame()) retry("Terminaldienst nicht bereit");
            }
            @Override public void onPageCommitVisible(WebView w, String url) {
                if (loading && url.equals(origin + "/")) {
                    web.removeCallbacks(reconnect);
                    search.setVisibility(View.GONE);
                }
            }
            @Override public void onPageFinished(WebView w, String url) {
                CookieManager.getInstance().flush();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) {
                String[] types = request.getResources();
                if (mic != null || !local(request.getOrigin()) || types.length != 1 ||
                        !PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(types[0])) {
                    request.deny();
                } else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(types);
                } else {
                    mic = request;
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
                }
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request) {
                if (mic == request) mic = null;
            }
            @Override public boolean onShowFileChooser(WebView w, ValueCallback<Uri[]> result,
                    FileChooserParams params) {
                if (picker != null || w.getUrl() == null || !local(Uri.parse(w.getUrl()))) return false;
                Intent choose = new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("image/*")
                    .addCategory(Intent.CATEGORY_OPENABLE);
                if (choose.resolveActivity(getPackageManager()) == null) return false;
                picker = result;
                startActivityForResult(choose, 2);
                return true;
            }
        });
        reconnect.run();
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] grants) {
        if (code != 1 || mic == null) return;
        PermissionRequest pending = mic;
        mic = null;
        if (grants.length == 1 && grants[0] == PackageManager.PERMISSION_GRANTED &&
                web.getUrl() != null && local(Uri.parse(web.getUrl())))
            pending.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
        else pending.deny();
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        if (request != 2 || picker == null) return;
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        picker.onReceiveValue(uri != null && "content".equals(uri.getScheme()) ? new Uri[]{uri} : null);
        picker = null;
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) fullscreen();
    }
    @Override protected void onResume() { super.onResume(); web.onResume(); }
    @Override protected void onPause() {
        web.onPause();
        CookieManager.getInstance().flush();
        super.onPause();
    }
    @Override protected void onDestroy() {
        closed = true;
        stopDiscovery();
        web.removeCallbacks(reconnect);
        if (picker != null) picker.onReceiveValue(null);
        if (mic != null) mic.deny();
        web.destroy();
        super.onDestroy();
    }
}
