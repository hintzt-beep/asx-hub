package com.ironpaw.app;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Iron Paw: opens the Iron Paw web app full screen. Links to anywhere else (CommSec, news) open in the phone's browser. */
public class MainActivity extends Activity {
    private WebView web;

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
