package de.b1home.terminal;

import android.Manifest;
import android.app.Activity;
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
    private final Runnable reconnect = () -> web.loadUrl(Station.ORIGIN + "/");

    private void fullscreen() {
        getWindow().getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION |
            View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_STABLE |
            View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
    }

    private boolean local(Uri u) {
        return "https".equals(u.getScheme()) && Station.AUTHORITY.equals(u.getEncodedAuthority());
    }

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        fullscreen();
        web = new WebView(this);
        setContentView(web);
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
                if (r.isForMainFrame()) {
                    w.removeCallbacks(reconnect);
                    w.postDelayed(reconnect, 8000);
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
        web.removeCallbacks(reconnect);
        if (picker != null) picker.onReceiveValue(null);
        if (mic != null) mic.deny();
        web.destroy();
        super.onDestroy();
    }
}
