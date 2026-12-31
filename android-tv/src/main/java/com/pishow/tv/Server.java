package com.pishow.tv;

import android.graphics.*;
import android.os.*;
import java.io.*;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;
import okhttp3.*;
import org.json.JSONObject;

final class Server {
    final Handler main = new Handler(Looper.getMainLooper());
    final OkHttpClient http = new OkHttpClient.Builder().readTimeout(20, TimeUnit.SECONDS).build();
    final String base, id;
    private boolean closed;

    Server(String base, String id) {
        this.base = base;
        this.id = id;
    }

    void close() {
        closed = true;
        http.dispatcher().cancelAll();
    }

    interface Reader<T> { T read(ResponseBody body) throws Exception; }

    private <T> void fetch(Request request, Reader<T> reader, Consumer<T> done) {
        http.newCall(request).enqueue(new Callback() {
            void complete(T result) {
                main.post(() -> { if (!closed) done.accept(result); });
            }
            public void onFailure(Call call, IOException e) { complete(null); }
            public void onResponse(Call call, Response response) {
                try (Response r = response) {
                    complete(r.isSuccessful() ? reader.read(r.body()) : null);
                } catch (Exception e) { complete(null); }
            }
        });
    }

    void api(String path, FormBody form, Consumer<JSONObject> done) {
        Request.Builder request = new Request.Builder().url(base + "/tv/" + path)
                .header("X-Pishow-TV", id).header("User-Agent", "PiShow Android TV");
        if (form != null) request.post(form);
        if (path.startsWith("music")) request.header("X-Pishow", "music");
        fetch(request.build(), body -> new JSONObject(body.string()), done);
    }

    void image(String path, File cache, Consumer<Bitmap> done) {
        fetch(new Request.Builder().url(base + path).build(), body -> {
            File file = File.createTempFile("slide", ".img", cache);
            try {
                try (FileOutputStream out = new FileOutputStream(file)) {
                    byte[] buffer = new byte[32768];
                    InputStream in = body.byteStream();
                    for (int n; (n = in.read(buffer)) > 0;) out.write(buffer, 0, n);
                }
                if (Build.VERSION.SDK_INT >= 28) {
                    return ImageDecoder.decodeBitmap(ImageDecoder.createSource(file), (d, info, src) -> {
                        int side = Math.max(info.getSize().getWidth(), info.getSize().getHeight());
                        if (side > 2560) d.setTargetSize(info.getSize().getWidth()*2560/side,
                                info.getSize().getHeight()*2560/side);
                    });
                }
                BitmapFactory.Options o = new BitmapFactory.Options();
                o.inJustDecodeBounds = true;
                BitmapFactory.decodeFile(file.getPath(), o);
                o.inJustDecodeBounds = false;
                o.inSampleSize = 1;
                while (Math.max(o.outWidth, o.outHeight) / o.inSampleSize > 2560) o.inSampleSize *= 2;
                return BitmapFactory.decodeFile(file.getPath(), o);
            } finally { file.delete(); }
        }, done);
    }
}
