package com.pishow.tv;

import android.graphics.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import androidx.media3.common.*;
import androidx.media3.exoplayer.ExoPlayer;
import org.json.JSONObject;

final class Show {
    final MainActivity ui;
    final Server server;
    final Music music;
    final Handler timer = new Handler(Looper.getMainLooper());
    static final int FADE = 180;
    Slide current, pending, outgoing;
    JSONObject savedDuringFetch;
    boolean paused, due = true, singleDecoder, closed;
    long remaining, deadline;
    final Runnable advance = this::next;

    Show(MainActivity ui, Server server) {
        this.ui = ui;
        this.server = server;
        music = new Music(server, () -> ui.notice("Музыка недоступна · повтор через 8 с"));
        fetch();
    }

    void close() {
        closed = true;
        timer.removeCallbacksAndMessages(null);
        music.enable(false);
        if (outgoing != null) outgoing.dispose();
        if (pending != null) pending.dispose();
        if (current != null) current.dispose();
        ui.stage.removeAllViews();
    }

    void fetch() {
        savedDuringFetch = null;
        server.api("slide", null, data -> {
            if (closed) return;
            if (data == null || data.isNull("url") || data.optString("url", "").isEmpty()) {
                if (data != null) music.enable(data.optBoolean("music"));
                ui.notice(data == null ? "Нет связи с PiShow · повтор через 5 с" : "Нет доступных файлов");
                timer.postDelayed(this::fetch, 5000);
                return;
            }
            pending = new Slide(data);
            if (savedDuringFetch != null) pending.update(savedDuringFetch);
            pending.prepare();
        });
    }

    void next() {
        due = true;
        timer.removeCallbacks(advance);
        if (current != null && current.player != null) current.player.pause();
        present();
    }

    void pause(boolean value) {
        if (paused == value) return;
        paused = value;
        if (value) {
            timer.removeCallbacks(advance);
            remaining = Math.max(0, deadline - SystemClock.uptimeMillis());
            if (current != null && current.player != null) current.player.pause();
        } else if (due) present();
        else play();
    }

    void play() {
        if (current == null || paused) return;
        if (current.player != null) current.player.play();
        else {
            deadline = SystemClock.uptimeMillis() + remaining;
            timer.postDelayed(advance, remaining);
        }
    }

    void present() {
        if (!due || paused || pending == null) return;
        Slide old = current;
        if (pending.waitDecoder) {
            if (old != null) old.freeze();
            pending.prepareVideo();
            return;
        }
        if (!pending.ready) return;
        current = pending;
        pending = null;
        due = false;
        remaining = current.data.optLong("seconds", 15) * 1000;
        current.apply();
        outgoing = old;
        if (old != null && old.player != null) blend(current);
        current.frame.animate().alpha(1).setDuration(FADE).start();
        play();
        // Keep the outgoing texture and decoder alive throughout the blend.
        // Fetch only after release so the decoder count never exceeds two.
        timer.postDelayed(() -> {
            if (old != null) old.dispose();
            if (current.player != null) current.player.setVolume(current.data.optBoolean("sound") ? 1 : 0);
            outgoing = null;
            fetch();
        }, FADE + 32);
    }

    void blend(Slide incoming) {
        Slide old = outgoing;
        if (old == null || old.player == null || current != incoming) return;
        float alpha = incoming.frame.getAlpha();
        if (old.data.optBoolean("sound")) old.player.setVolume(1 - alpha);
        if (incoming.player != null && incoming.data.optBoolean("sound"))
            incoming.player.setVolume(alpha);
        if (alpha < 1) timer.postDelayed(() -> blend(incoming), 16);
    }

    void settings(JSONObject model) {
        if (current != null) {
            boolean durationChanged = current.data.optLong("seconds") != model.optLong("seconds");
            current.update(model);
            current.apply();
            if (!current.video && !due && durationChanged) {
                remaining = current.data.optLong("seconds", 15) * 1000;
                timer.removeCallbacks(advance);
                play();
            }
        }
        if (pending != null) pending.update(model);
        else savedDuringFetch = model;
    }

    final class Slide implements Player.Listener {
        final JSONObject data;
        final FrameLayout frame = new FrameLayout(ui);
        final ImageView back = new ImageView(ui);
        final boolean video;
        TextureView texture;
        Bitmap staticBackground;
        ExoPlayer player;
        boolean ready, waitDecoder;
        long lastPosition = -1, progress;
        final Runnable timeout = this::failed;
        final Runnable watch = this::check;
        final Runnable transition = this::nearEnd;
        final Runnable sample = this::background;

        Slide(JSONObject data) {
            this.data = data;
            video = data.optBoolean("video");
            frame.setBackgroundColor(Color.BLACK);
            // Keep the TextureView attached for offscreen first-frame rendering.
            frame.setAlpha(0.001f);
            back.setScaleType(ImageView.ScaleType.CENTER_CROP);
            back.setAlpha(.32f);
            if (Build.VERSION.SDK_INT >= 31)
                back.setRenderEffect(RenderEffect.createBlurEffect(38,38, Shader.TileMode.CLAMP));
            frame.addView(back);
            ui.stage.addView(frame);
        }

        void prepare() {
            String path = data.optString(video ? "background" : "url");
            if (path.startsWith("/")) server.image(path, ui.getCacheDir(), bitmap -> {
                if (closed || (this != pending && this != current)) return;
                if (video) staticBackground = bitmap;
                if (bitmap != null && (!video || !ready || !data.optBoolean("dynamic")))
                    back.setImageBitmap(bitmap);
                if (video) return;
                if (bitmap == null) { failed(); return; }
                ImageView photo = new ImageView(ui);
                photo.setScaleType(ImageView.ScaleType.FIT_CENTER);
                photo.setImageBitmap(bitmap);
                frame.addView(photo);
                ready = true;
                present();
            });
            if (!video) {
                if (!path.startsWith("/")) failed();
                return;
            }
            waitDecoder = singleDecoder && current != null && current.player != null;
            if (waitDecoder) present();
            else prepareVideo();
        }

        @androidx.annotation.OptIn(markerClass = androidx.media3.common.util.UnstableApi.class)
        void prepareVideo() {
            waitDecoder = false;
            texture = new TextureView(ui);
            frame.addView(texture);
            player = new ExoPlayer.Builder(ui)
                    .setLoadControl(new androidx.media3.exoplayer.DefaultLoadControl.Builder()
                            .setBufferDurationsMs(2500, 10000, 500, 1500)
                            .setTargetBufferBytes(16 * 1024 * 1024).build())
                    .build();
            player.setVolume(0);
            player.addListener(this);
            player.setVideoTextureView(texture);
            player.setMediaItem(MediaItem.fromUri(server.base + data.optString("url")));
            player.prepare();
            timer.postDelayed(timeout, 20000);
        }

        public void onVideoSizeChanged(VideoSize size) {
            if (size.height == 0 || size.width == 0) return;
            float ratio = size.width * size.pixelWidthHeightRatio / size.height;
            int width = Math.min(ui.stage.getWidth(), Math.round(ui.stage.getHeight()*ratio));
            texture.setLayoutParams(new FrameLayout.LayoutParams(width, Math.round(width/ratio), Gravity.CENTER));
        }

        public void onRenderedFirstFrame() {
            timer.removeCallbacks(timeout);
            ready = true;
            present();
        }

        public void onPlaybackStateChanged(int state) {
            if (state == Player.STATE_ENDED && this == current) next();
        }

        public void onPlayerError(PlaybackException e) { failed(); }

        void failed() {
            if (closed) return;
            if (this == current) { next(); return; }
            if (this != pending) return;
            if (video && current != null && current.player != null && !singleDecoder) {
                singleDecoder = true;
                release();
                frame.removeView(texture);
                waitDecoder = true;
                present();
                return;
            }
            dispose();
            pending = null;
            ui.notice("Файл недоступен · пропускаю");
            timer.postDelayed(Show.this::fetch, 1200);
        }

        // STATE_ENDED remains the fallback for unknown durations and slow networks.
        void nearEnd() {
            if (player == null || current != this || due) return;
            long left = player.getDuration() - player.getCurrentPosition();
            if (!paused && player.isPlaying() && left > 0 && left <= FADE
                    && pending != null && pending.ready) {
                due = true;
                present();
                return;
            }
            timer.postDelayed(transition, paused || left < 0 ? 300 : Math.max(24, Math.min(500,left-FADE)));
        }

        void check() {
            if (player == null || this != current) return;
            long pos = player.getCurrentPosition();
            long now = SystemClock.uptimeMillis();
            if (paused || due || pos != lastPosition) progress = now;
            else if (now - progress > 12000) { next(); return; }
            lastPosition = pos;
            timer.postDelayed(watch, 1000);
        }

        void background() {
            if (player == null || !data.optBoolean("dynamic")) return;
            if (!paused && texture.isAvailable() && (texture.getWidth() < frame.getWidth()-2
                    || texture.getHeight() < frame.getHeight()-2)) back.setImageBitmap(texture.getBitmap(48, 27));
            timer.postDelayed(sample, 180);
        }

        void update(JSONObject model) {
            JSONObject values = model.optJSONObject("values");
            try {
                data.put("music", values.optBoolean("mpd_music"));
                data.put("sound", values.optBoolean("video_sound"));
                data.put("dynamic", model.optBoolean("dynamic"));
                data.put("seconds", model.optInt("seconds"));
                data.put("counter", values.optBoolean("show_counters") ? data.optString("position") : null);
                String name = data.optString("filename").replace('\\','/');
                if ("short".equals(model.optString("name_mode"))) name = name.substring(name.lastIndexOf('/')+1);
                data.put("name", values.optBoolean("show_names") ? name.replaceFirst("\\.[^./]+$", "") : null);
            } catch (org.json.JSONException e) { throw new IllegalStateException(e); }
        }

        void apply() {
            music.enable(data.optBoolean("music"));
            String counter = data.isNull("counter") ? "" : data.optString("counter");
            String name = data.isNull("name") ? "" : data.optString("name");
            ui.caption.setText(name);
            ui.counter.setText(counter);
            if (player == null) return;
            player.setVolume(data.optBoolean("sound") ? 1 : 0);
            timer.removeCallbacks(watch);
            timer.removeCallbacks(transition);
            timer.removeCallbacks(sample);
            if (!data.optBoolean("dynamic")) back.setImageBitmap(staticBackground);
            nearEnd();
            check();
            background();
        }

        void freeze() {
            if (player == null) return;
            ImageView still = new ImageView(ui);
            still.setImageBitmap(texture.getBitmap());
            frame.addView(still);
            release();
        }

        void release() {
            timer.removeCallbacks(timeout);
            timer.removeCallbacks(watch);
            timer.removeCallbacks(transition);
            timer.removeCallbacks(sample);
            if (player != null) {
                player.removeListener(this);
                player.release();
                player = null;
            }
        }

        void dispose() {
            release();
            ui.stage.removeView(frame);
        }
    }
}
