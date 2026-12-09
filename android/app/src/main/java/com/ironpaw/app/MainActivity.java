package com.ironpaw.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Scanner;

/** Iron Paw: opens the Iron Paw web app full screen. Links to anywhere else (CommSec, news) open in the phone's browser. */
public class MainActivity extends Activity {
    private WebView web;
    private boolean checkedForUpdate = false;

    // Each new build publishes {"version": N} next to the APK; if N is newer than this app, offer the update.
    private static final String VERSION_URL = "https://raw.githubusercontent.com/hintzt-beep/asx-hub/apk/version.json";
    private static final String APK_URL = "https://github.com/hintzt-beep/asx-hub/raw/apk/IronPaw.apk";

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#080A09"));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);          // the app is built with Streamlit, which needs JavaScript
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                String host = req.getUrl().getHost();
                if (host != null && (host.endsWith("streamlit.app") || host.endsWith("streamlit.io"))) {
                    return false;  // Iron Paw itself (and Streamlit's wake-up page) stays inside the app
                }
                startActivity(new Intent(Intent.ACTION_VIEW, req.getUrl()));
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) {
                    view.loadDataWithBaseURL(null,
                        "<html><body style='background:#080A09;color:#E6EAE6;font-family:sans-serif;padding:32px'>"
                        + "<h2 style='color:#9BFF57'>Iron Paw can't connect</h2><p>Check your internet, then tap below.</p>"
                        + "<a href='" + BuildConfig.APP_URL + "' style='color:#080A09;background:#9BFF57;padding:12px 20px;"
                        + "text-decoration:none;font-weight:bold;display:inline-block'>Try again</a></body></html>",
                        "text/html", "utf-8", null);
                }
            }
        });
        setContentView(web);
        if (saved != null) web.restoreState(saved); else web.loadUrl(BuildConfig.APP_URL);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (!checkedForUpdate) {
            checkedForUpdate = true;
            new Thread(this::checkForUpdate).start();
        }
    }

    private void checkForUpdate() {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(VERSION_URL).openConnection();
            c.setConnectTimeout(5000);
            c.setReadTimeout(5000);
            c.setUseCaches(false);
            String body;
            try (InputStream in = c.getInputStream(); Scanner sc = new Scanner(in, "UTF-8").useDelimiter("\\A")) {
                body = sc.hasNext() ? sc.next() : "";
            }
            final int latest = Integer.parseInt(body.replaceAll("[^0-9]", ""));
            if (latest > BuildConfig.VERSION_CODE) {
                runOnUiThread(() -> {
                    if (isFinishing()) return;
                    new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                        .setTitle("Iron Paw update available")
                        .setMessage("A newer version (build " + latest + ") is ready. You have build " + BuildConfig.VERSION_CODE
                            + ".\n\nTap Update to download it, then open the download and tap Install. Your account and history stay as they are.")
                        .setPositiveButton("Update", (d, w) -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(APK_URL))))
                        .setNegativeButton("Later", null)
                        .show();
                });
            }
        } catch (Exception ignored) {
            // no internet or no version file yet: just open the app as normal
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (intent != null && intent.getData() != null && "ironpaw".equals(intent.getData().getScheme())) {
            web.loadUrl(BuildConfig.APP_URL);  // opened from an alert: show the latest signals
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
