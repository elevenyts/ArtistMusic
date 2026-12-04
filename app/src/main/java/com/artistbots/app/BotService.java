package com.artistbots.app;

import android.app.*;
import android.content.Intent;
import android.os.*;
import java.io.*;
import java.net.*;
import java.util.*;

public class BotService extends Service {
    static final String PROOT = "https://github.com/proot-me/proot/releases/download/v5.3.0/proot-v5.3.0-aarch64-static";
    static final String ROOTFS = "https://cdimage.ubuntu.com/ubuntu-base/noble/daily/current/noble-base-arm64.tar.gz";
    Process proc;
    PowerManager.WakeLock wl;
    PrintWriter log;
    int gen = 0;

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent in, int f, int id) {
        String a = in == null ? "" : String.valueOf(in.getAction());
        kill();
        if (a.equals("stop")) {
            if (wl != null) { wl.release(); wl = null; }
            stopForeground(true); stopSelf();
            return START_NOT_STICKY;
        }
        getSystemService(NotificationManager.class).createNotificationChannel(
            new NotificationChannel("bot", "Bot", NotificationManager.IMPORTANCE_LOW));
        startForeground(1, new Notification.Builder(this, "bot").setContentTitle("Artistbots")
            .setContentText("Bot service is running").setSmallIcon(android.R.drawable.ic_media_play).build());
        if (wl == null) {
            wl = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ab:bot");
            wl.acquire();
        }
        final int g = ++gen;
        new Thread(() -> work(g)).start();
        return START_STICKY;
    }

    void kill() {
        gen++;
        Process p = proc; proc = null;
        if (p != null) p.destroyForcibly();
    }

    synchronized void say(String s) { if (log != null) log.println(s); }

    void work(int g) {
        File base = getFilesDir();
        try {
            log = new PrintWriter(new FileWriter(new File(base, "log.txt"), false), true);
            File proot = new File(base, "proot"), root = new File(base, "rootfs"), tmp = new File(base, "tmp");
            tmp.mkdirs();
            if (!proot.exists()) { say("Downloading proot..."); get(PROOT, proot); }
            proot.setExecutable(true, false);
            if (!new File(root, "usr/bin").exists()) {
                say("Downloading Ubuntu (about 28 MB)...");
                File tar = new File(base, "rootfs.tar.gz");
                get(ROOTFS, tar);
                root.mkdirs();
                say("Extracting...");
                exec(new String[]{"/system/bin/tar", "-xzf", tar.getPath(), "-C", root.getPath()}, tmp);
                tar.delete();
                if (!new File(root, "usr/bin").exists()) throw new Exception("Extract failed");
            }
            new File(root, "etc").mkdirs();
            put(new File(root, "etc/resolv.conf"), "nameserver 8.8.8.8\nnameserver 1.1.1.1\n".getBytes());
            new File(root, "root").mkdirs();
            put(new File(root, "root/deploy.sh"), read(new File(base, "deploy.sh")));
            List<String> c = new ArrayList<>(Arrays.asList(proot.getPath(), "-0", "--link2symlink",
                "-r", root.getPath(), "-b", "/dev", "-b", "/proc", "-b", "/sys"));
            File zip = new File(base, "bot.zip");
            if (zip.exists()) { c.add("-b"); c.add(zip.getPath() + ":/tmp/bot.zip"); }
            c.addAll(Arrays.asList("-w", "/root", "/usr/bin/env", "-i", "HOME=/root", "LANG=C.UTF-8", "TERM=xterm",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "/bin/bash", "/root/deploy.sh"));
            int code = exec(c.toArray(new String[0]), tmp);
            say("Bot process ended (code " + code + ")");
        } catch (Exception e) { say("ERROR: " + e); }
        if (g == gen) {
            if (wl != null) { wl.release(); wl = null; }
            stopForeground(true); stopSelf();
        }
    }

    int exec(String[] c, File tmp) throws Exception {
        ProcessBuilder pb = new ProcessBuilder(c);
        pb.environment().put("PROOT_TMP_DIR", tmp.getPath());
        pb.environment().put("PROOT_NO_SECCOMP", "1");
        pb.redirectErrorStream(true);
        Process p = pb.start();
        proc = p;
        BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream()));
        String l;
        while ((l = r.readLine()) != null) say(l);
        return p.waitFor();
    }

    void get(String u, File dst) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        c.setConnectTimeout(20000); c.setReadTimeout(30000);
        c.setRequestProperty("User-Agent", "Artistbots");
        InputStream in = c.getInputStream();
        FileOutputStream o = new FileOutputStream(dst);
        byte[] b = new byte[65536]; int n;
        long tot = 0, len = c.getContentLengthLong(), last = -10;
        while ((n = in.read(b)) > 0) {
            o.write(b, 0, n); tot += n;
            if (len > 0) { long p = tot * 100 / len; if (p >= last + 10) { last = p; say("  " + p + "%"); } }
        }
        o.close(); in.close();
    }

    byte[] read(File f) throws Exception {
        FileInputStream in = new FileInputStream(f);
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] b = new byte[8192]; int n;
        while ((n = in.read(b)) > 0) o.write(b, 0, n);
        in.close();
        return o.toByteArray();
    }

    void put(File f, byte[] d) throws Exception {
        FileOutputStream o = new FileOutputStream(f);
        o.write(d); o.close();
    }
}
