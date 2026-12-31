package com.pishow.tv;

import android.media.*;
import okhttp3.*;
import okio.ByteString;
import java.util.concurrent.ArrayBlockingQueue;

final class Music {
    private final Server server;
    private Stream stream;
    private volatile boolean warned;
    private final Runnable warning;

    Music(Server server, Runnable warning) {
        this.server = server;
        this.warning = warning;
    }

    void enable(boolean on) {
        if (on == (stream != null)) return;
        if (!on) {
            warned = false;
            stream.close();
            stream = null;
            return;
        }
        stream = new Stream();
        stream.start();
    }

    private final class Stream extends WebSocketListener {
        final ArrayBlockingQueue<byte[]> queue = new ArrayBlockingQueue<>(12);
        WebSocket socket;
        Thread writer;
        volatile boolean stopped;

        void start() {
            server.api("music", new FormBody.Builder().build(), data -> {
                if (stopped) return;
                if (data == null) { retry(); return; }
                socket = server.http.newWebSocket(new Request.Builder()
                        .url(server.base + "/tv/pcm").header("Origin", "null").build(), this);
                writer = new Thread(this::play, "PiShow PCM");
                writer.start();
            });
        }

        void play() {
            AudioTrack track = null;
            try {
                track = new AudioTrack.Builder().setAudioFormat(new AudioFormat.Builder()
                        .setSampleRate(44100).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
                        .setBufferSizeInBytes(88200).build();
                track.setVolume(0.6f);
                int buffered = 0;
                while (!stopped) {
                    byte[] chunk = queue.poll(25, java.util.concurrent.TimeUnit.SECONDS);
                    if (chunk == null || track.write(chunk, 0, chunk.length) < 0) break;
                    if (++buffered == 3) {
                        track.play();
                        warned = false;
                    }
                }
            } catch (InterruptedException | RuntimeException ignored) {
            } finally {
                if (track != null) track.release();
                retry();
            }
        }

        void close() {
            stopped = true;
            if (socket != null) socket.cancel();
            if (writer != null) writer.interrupt();
        }

        void retry() {
            server.main.post(() -> {
                if (stopped) return;
                close();
                if (!warned) warning.run();
                warned = true;
                server.main.postDelayed(() -> {
                    if (stream == this) {
                        stream = null;
                        enable(true);
                    }
                }, 8000);
            });
        }

        public void onOpen(WebSocket ws, Response response) { ws.send(server.id); }
        public void onMessage(WebSocket ws, ByteString data) { queue.offer(data.toByteArray()); }
        public void onClosing(WebSocket ws, int code, String reason) { retry(); }
        public void onFailure(WebSocket ws, Throwable error, Response response) { retry(); }
    }
}
