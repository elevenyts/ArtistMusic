package com.artistbots.app;

import android.app.Activity;
import android.content.*;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.webkit.*;
import java.io.*;
import java.net.*;
import java.security.KeyStore;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

public class MainActivity extends Activity {
    WebView w;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(0xFF101014);
        w = new WebView(this);
        w.getSettings().setJavaScriptEnabled(true);
        w.getSettings().setDomStorageEnabled(true);
        w.addJavascriptInterface(new Bridge(), "App");
        setContentView(w);
        load();
    }

    void load() {
        File f = new File(getFilesDir(), "ui.html");
        w.loadUrl(f.exists() ? "file://" + f.getPath() : "file:///android_asset/index.html");
    }

    void js(String s) { runOnUiThread(() -> w.evaluateJavascript(s, null)); }

    @Override public void onBackPressed() {
        if (w.canGoBack()) w.goBack(); else super.onBackPressed();
    }

    class Bridge {
        @JavascriptInterface public void copy(String t) {
            ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("a", t));
        }
        @JavascriptInterface public void deploy(String script) {
            try {
                FileOutputStream o = new FileOutputStream(new File(getFilesDir(), "deploy.sh"));
                o.write(script.getBytes("UTF-8")); o.close();
            } catch (Exception e) { return; }
            startForegroundService(new Intent(MainActivity.this, BotService.class).setAction("start"));
        }
        @JavascriptInterface public void stop() {
            startService(new Intent(MainActivity.this, BotService.class).setAction("stop"));
        }
        @JavascriptInterface public String logs() {
            try {
                File f = new File(getFilesDir(), "log.txt");
                if (!f.exists()) return "No logs yet";
                long len = f.length(), st = Math.max(0, len - 6000);
                RandomAccessFile r = new RandomAccessFile(f, "r");
                r.seek(st);
                byte[] b = new byte[(int) (len - st)];
                r.readFully(b); r.close();
                return new String(b, "UTF-8");
            } catch (Exception e) { return ""; }
        }
        @JavascriptInterface public void batt() {
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())));
            } catch (Exception e) {
                startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            }
        }
        @JavascriptInterface public void save(String k, String v) {
            getSharedPreferences("p", 0).edit().putString(k, enc(v)).apply();
        }
        @JavascriptInterface public String load(String k) {
            String v = getSharedPreferences("p", 0).getString(k, null);
            return v == null ? "" : dec(v);
        }
        @JavascriptInterface public void pickZip() {
            Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            i.setType("*/*");
            startActivityForResult(i, 1);
        }
        @JavascriptInterface public void updateUi(String url) {
            new Thread(() -> {
                try {
                    HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                    c.setConnectTimeout(10000);
                    InputStream in = c.getInputStream();
                    ByteArrayOutputStream o = new ByteArrayOutputStream();
                    byte[] bf = new byte[8192]; int n;
                    while ((n = in.read(bf)) > 0) o.write(bf, 0, n);
                    if (!new String(o.toByteArray(), "UTF-8").contains("<html")) throw new Exception("bad");
                    FileOutputStream fo = new FileOutputStream(new File(getFilesDir(), "ui.html"));
                    fo.write(o.toByteArray()); fo.close();
                    runOnUiThread(() -> MainActivity.this.load());
                } catch (Exception e) { js("toast('Update failed. Check the URL')"); }
            }).start();
        }
        @JavascriptInterface public String uiSource() {
            try {
                File f = new File(getFilesDir(), "ui.html");
                return rd(f.exists() ? new FileInputStream(f) : getAssets().open("index.html"));
            } catch (Exception e) { return ""; }
        }
        @JavascriptInterface public void applyUi(String html) {
            try {
                FileOutputStream fo = new FileOutputStream(new File(getFilesDir(), "ui.html"));
                fo.write(html.getBytes("UTF-8")); fo.close();
                runOnUiThread(() -> MainActivity.this.load());
            } catch (Exception e) { js("toast('Save failed')"); }
        }
        @JavascriptInterface public void openUrl(String u) {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(u)));
        }
        @JavascriptInterface public void rebuild(String repo, String tok, String html) {
            new Thread(() -> {
                try {
                    String u = "https://api.github.com/repos/" + repo + "/contents/app/src/main/assets/index.html";
                    String r = http("GET", u, tok, null);
                    java.util.regex.Matcher m = java.util.regex.Pattern.compile("\"sha\"\\s*:\\s*\"([0-9a-f]+)\"").matcher(r);
                    String sha = m.find() ? ",\"sha\":\"" + m.group(1) + "\"" : "";
                    String body = "{\"message\":\"Edit UI from app\",\"content\":\"" + Base64.encodeToString(html.getBytes("UTF-8"), Base64.NO_WRAP) + "\"" + sha + "}";
                    http("PUT", u, tok, body);
                    js("toast('Pushed. APK build takes 4-5 min, then open Releases')");
                } catch (Exception e) {
                    js("toast('Rebuild failed: " + String.valueOf(e.getMessage()).replace("'", "") + "')");
                }
            }).start();
        }
        @JavascriptInterface public void resetUi() {
            new File(getFilesDir(), "ui.html").delete();
            runOnUiThread(() -> MainActivity.this.load());
        }
    }

    @Override protected void onActivityResult(int rq, int rs, Intent d) {
        if (rq == 1 && rs == RESULT_OK && d != null) {
            try {
                InputStream in = getContentResolver().openInputStream(d.getData());
                OutputStream out = new FileOutputStream(new File(getFilesDir(), "bot.zip"));
                byte[] bf = new byte[16384]; int n;
                while ((n = in.read(bf)) > 0) out.write(bf, 0, n);
                in.close(); out.close();
                js("onZip('bot.zip')");
            } catch (Exception e) { js("toast('Zip copy failed')"); }
        }
    }

    String rd(InputStream in) throws Exception {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] bf = new byte[8192]; int n;
        while ((n = in.read(bf)) > 0) o.write(bf, 0, n);
        in.close();
        return new String(o.toByteArray(), "UTF-8");
    }

    String http(String m, String u, String tok, String body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        c.setRequestMethod(m);
        c.setConnectTimeout(15000);
        c.setRequestProperty("Authorization", "Bearer " + tok);
        c.setRequestProperty("Accept", "application/vnd.github+json");
        if (body != null) { c.setDoOutput(true); c.getOutputStream().write(body.getBytes("UTF-8")); }
        int code = c.getResponseCode();
        if (code == 404 && m.equals("GET")) return "";
        if (code >= 400) throw new Exception("HTTP " + code);
        return rd(c.getInputStream());
    }

    SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (!ks.containsAlias("ab")) {
            KeyGenerator g = KeyGenerator.getInstance("AES", "AndroidKeyStore");
            g.init(new KeyGenParameterSpec.Builder("ab", KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            g.generateKey();
        }
        return (SecretKey) ks.getKey("ab", null);
    }

    String enc(String s) {
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, key());
            byte[] iv = c.getIV(), e = c.doFinal(s.getBytes("UTF-8")), r = new byte[iv.length + e.length];
            System.arraycopy(iv, 0, r, 0, iv.length);
            System.arraycopy(e, 0, r, iv.length, e.length);
            return Base64.encodeToString(r, Base64.NO_WRAP);
        } catch (Exception x) { return ""; }
    }

    String dec(String s) {
        try {
            byte[] r = Base64.decode(s, Base64.NO_WRAP);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, r, 0, 12));
            return new String(c.doFinal(r, 12, r.length - 12), "UTF-8");
        } catch (Exception x) { return ""; }
    }
}
