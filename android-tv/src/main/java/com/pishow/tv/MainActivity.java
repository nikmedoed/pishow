package com.pishow.tv;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.UUID;
import java.util.List;
import java.util.Collections;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    FrameLayout root, stage;
    Settings options;
    TextView caption, counter, message;
    LinearLayout controls, bar, metadata;
    TextView menuHint;
    SharedPreferences prefs;
    Server server;
    Show show;
    Dialog dialog;
    boolean active;
    Discovery discovery;
    final Handler main = new Handler(Looper.getMainLooper());
    final Runnable hide = () -> controls.setVisibility(View.GONE);
    final Runnable clear = () -> message.setText("");

    int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    GradientDrawable fill(int color) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color);
        bg.setCornerRadius(dp(12));
        return bg;
    }

    TextView label(String text, int size) {
        TextView v = new TextView(this);
        v.setText(text);
        v.setTextColor(Color.WHITE);
        v.setTextSize(size);
        v.setShadowLayer(5, 1, 2, Color.BLACK);
        v.setPadding(dp(12), dp(8), dp(12), dp(8));
        return v;
    }

    void style(TextView v) {
        v.setFocusable(true);
        v.setClickable(true);
        v.setTextSize(16);
        v.setMinHeight(dp(46));
        v.setPadding(dp(14),dp(8),dp(14),dp(8));
        v.setBackground(fill(0x00203142));
        v.setOnFocusChangeListener((view, focused) -> {
            v.setBackground(fill(focused ? 0xff86f2d4 : 0x00203142));
            v.setTextColor(focused ? 0xff09252a : Color.WHITE);
            v.animate().scaleX(focused ? 1.025f : 1).scaleY(focused ? 1.025f : 1).setDuration(110);
        });
    }

    TextView button(LinearLayout panel, String text, Runnable action) {
        TextView b = label(text,16);
        b.setShadowLayer(0,0,0,0);
        b.setGravity(Gravity.CENTER_VERTICAL);
        style(b);
        b.setOnClickListener(v -> action.run());
        panel.addView(b);
        return b;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("tv", MODE_PRIVATE);
        if (!prefs.contains("id")) prefs.edit().putString("id","lg-"+UUID.randomUUID().toString().replace("-","")).apply();
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        stage = new FrameLayout(this);
        root.addView(stage);
        metadata = new LinearLayout(this);
        metadata.setGravity(Gravity.BOTTOM);
        metadata.setBaselineAligned(false);
        metadata.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        caption = new TextView(this);
        counter = new TextView(this);
        counter.setGravity(Gravity.RIGHT);
        counter.setSingleLine();
        metadata.addView(caption,new LinearLayout.LayoutParams(0,-2,1));
        metadata.addView(counter);
        root.addView(metadata,new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM));
        root.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> {
            if (r-l != or-ol || b-t != ob-ot) layoutMetadata(r-l,b-t);
        });
        message = label("",17);
        root.addView(message,new FrameLayout.LayoutParams(-2,-2,Gravity.TOP|Gravity.CENTER_HORIZONTAL));
        controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.VERTICAL);
        controls.setGravity(Gravity.CENTER_HORIZONTAL);
        menuHint = label("Перейти к кнопке       OK  Выбрать       Назад  Закрыть меню",14);
        menuHint.setGravity(Gravity.CENTER);
        menuHint.setIncludeFontPadding(false);
        menuHint.setCompoundDrawablesWithIntrinsicBounds(R.drawable.menu_arrows,0,0,0);
        menuHint.setCompoundDrawablePadding(dp(8));
        menuHint.setTextColor(0xffbbcede);
        controls.addView(menuHint, LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bar = new LinearLayout(this);
        controls.setBackground(fill(0xf0131f2e));
        controls.setPadding(dp(12),dp(10),dp(12),dp(10));
        controls.setVisibility(View.GONE);
        controls.addView(bar);
        FrameLayout.LayoutParams placement = new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
        placement.bottomMargin = dp(56);
        root.addView(controls,placement);
        setContentView(root);
        if (Build.VERSION.SDK_INT >= 33) getOnBackInvokedDispatcher()
                .registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
    }

    // Match the webOS overlay at 1920 × 1080 and scale with the TV viewport.
    void layoutMetadata(int width,int height) {
        float scale = width / 1920f;
        int inset = Math.round(width * .0125f);
        metadata.setPadding(inset,0,inset,Math.round(height * .0125f));
        // Leave at most 87% for the path. Large counters can reserve more space.
        counter.setMinWidth(Math.round(width * .105f));
        counter.setPadding(Math.round(12 * scale),0,0,0);
        for (TextView text : new TextView[]{caption,counter}) {
            text.setIncludeFontPadding(false);
            text.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX,23 * scale);
            text.setTextColor(0xb8ffffff);
            text.setShadowLayer(6 * scale,0,2 * scale,Color.BLACK);
        }
    }

    void back() {
        if (options != null) options.cancel();
        else if (controls.getVisibility() == View.VISIBLE) hide.run();
        else finish();
    }

    // API 26–32 only. Android 13+ uses the dispatcher registered above.
    @android.annotation.SuppressLint("GestureBackNavigation")
    @Override public void onBackPressed() { back(); }

    @Override public void onStart() {
        super.onStart();
        active = true;
        String saved = prefs.getString("base","");
        if (saved.isEmpty()) {
            address(true);
            return;
        }
        discovery = new Discovery();
        discovery.search(Collections.singletonList(saved), Collections.emptyList(), base -> {
            discovery = null;
            if (!active) return;
            if (base != null) connect(base);
            else address(true);
        });
    }

    @Override public void onStop() {
        active = false;
        cancelDiscovery();
        if (dialog != null) dialog.dismiss();
        hide.run();
        stopShow();
        super.onStop();
    }

    void stopShow() {
        if (options != null) options.close();
        if (show != null) show.close();
        if (server != null) server.close();
        server = null;
        show = null;
        caption.setText("");
        counter.setText("");
    }

    void connect(String base) {
        stopShow();
        server = new Server(base,prefs.getString("id",""));
        show = new Show(this,server);
    }

    void notice(String text) {
        message.setText(text);
        main.removeCallbacks(clear);
        main.postDelayed(clear,3500);
    }

    LinearLayout panel(String title) {
        hide.run();
        boolean resume = show != null && !show.paused;
        if (show != null) show.pause(true);
        dialog = new Dialog(this);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setOnDismissListener(d -> {
            if (dialog != d) return;
            cancelDiscovery();
            dialog = null;
            if (!active) return;
            if (show == null) finish();
            else if (resume) show.pause(false);
        });
        ScrollView scroll = new ScrollView(this);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22),dp(16),dp(22),dp(16));
        box.addView(label(title,24));
        scroll.addView(box);
        dialog.setContentView(scroll);
        dialog.show();
        dialog.getWindow().setBackgroundDrawable(fill(0xff121f30));
        dialog.getWindow().setLayout(dp(480), -2);
        return box;
    }

    EditText field(LinearLayout box,String value,String hint) {
        EditText e = new EditText(this);
        e.setSingleLine();
        e.setHint(hint);
        e.setText(value);
        e.setTextSize(17);
        e.setSelectAllOnFocus(true);
        box.addView(e);
        return e;
    }

    void cancelDiscovery() {
        if (discovery != null) discovery.cancel();
        discovery = null;
    }

    void search(TextView status, List<String> preferred, List<String> hosts) {
        cancelDiscovery();
        discovery = new Discovery();
        status.setText(hosts.isEmpty() ? "Проверяю адрес…" : "Ищу PiShow в локальной сети…");
        Dialog owner = dialog;
        discovery.search(preferred,hosts,base -> {
            if (!active || owner != dialog || !owner.isShowing()) return;
            discovery = null;
            if (base == null) {
                status.setText("PiShow не найден. Проверьте сеть или введите адрес.");
                return;
            }
            prefs.edit().putString("base",base).apply();
            connect(base);
            owner.dismiss();
        });
    }

    void address(boolean automatic) {
        connectionOptions(panel("PiShow   /   Подключение"),automatic);
    }

    void connectionOptions(LinearLayout box, boolean automatic) {
        String saved = prefs.getString("base","");
        TextView status = label(saved.isEmpty() ? "Выберите способ подключения" : saved,15);
        box.addView(status);
        Runnable scan = () -> {
            List<String> hosts = Discovery.network(this);
            if (hosts.isEmpty()) {
                status.setText("Подключите Wi-Fi или Ethernet и повторите поиск");
                return;
            }
            search(status, Collections.emptyList(),hosts);
        };
        TextView auto = button(box,"Найти PiShow автоматически",scan);
        List<String> hosts = Discovery.network(this);
        if (!hosts.isEmpty()) {
            String first = hosts.get(0);
            String prefix = first.substring(0,first.lastIndexOf('.')+1);
            button(box,"Ввести последние цифры   ·   "+prefix+"…", () -> manual(box,prefix,""));
        }
        button(box,"Ввести полный адрес", () -> manual(box,"",saved));
        auto.requestFocus();
        if (automatic) scan.run();
    }

    void manual(LinearLayout box,String prefix,String initial) {
        cancelDiscovery();
        box.removeAllViews();
        box.addView(label("PiShow   /   Адрес сервера",22));
        boolean quick = !prefix.isEmpty();
        box.addView(label(quick ? "Введите последнее число IP-адреса" : "IP, имя сервера или URL с портом",15));
        LinearLayout row = new LinearLayout(this);
        box.addView(row);
        if (quick) row.addView(label(prefix,21));
        EditText entry = field(row,initial,quick ? "1–254" : "192.168.1.10:7777");
        entry.setLayoutParams(new LinearLayout.LayoutParams(0,-2,1));
        entry.setInputType(quick ? android.text.InputType.TYPE_CLASS_NUMBER :
                android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        TextView status = label("Без порта проверю 7777 и 8000",14);
        TextView go = button(box,"Подключить", () -> {
            String value = entry.getText().toString().trim();
            if (quick && (!value.matches("[0-9]{1,3}") || Integer.parseInt(value)<1 || Integer.parseInt(value)>254)) {
                status.setText("Введите число от 1 до 254");
                return;
            }
            List<String> urls = Targets.candidates(prefix+(quick ? Integer.parseInt(value) : value));
            if (urls.isEmpty()) { status.setText("Проверьте адрес"); return; }
            search(status,urls,Collections.emptyList());
        });
        entry.setOnEditorActionListener((v,action,event) -> { go.performClick(); return true; });
        box.addView(status);
        button(box,"Вернуться к поиску", () -> {
            cancelDiscovery();
            box.removeAllViews();
            box.addView(label("PiShow   /   Подключение",24));
            connectionOptions(box,true);
        });
        entry.requestFocus();
    }

    void menu() {
        bar.removeAllViews();
        boolean firstOpen = !prefs.getBoolean("menuHintSeen",false);
        menuHint.setVisibility(firstOpen ? View.VISIBLE : View.GONE);
        if (firstOpen) prefs.edit().putBoolean("menuHintSeen",true).apply();
        controls.setVisibility(View.VISIBLE);
        button(bar,show.paused ? "Продолжить" : "Пауза", () -> {
            show.pause(!show.paused);
            hide.run();
            notice(show.paused ? "Пауза" : "");
        });
        button(bar,"Следующий",this::skip);
        JSONObject data = show.current == null ? new JSONObject() : show.current.data;
        button(bar,data.optBoolean("music") ? "Музыка · вкл" : "Музыка · выкл", () -> settings("mpd_music"));
        button(bar,data.optBoolean("sound") ? "Звук видео · вкл" : "Звук видео · выкл", () -> settings("video_sound"));
        button(bar,"Настройки", () -> settings(null));
        bar.getChildAt(0).requestFocus();
        resetHide();
    }


    void settings(String toggle) {
        hide.run();
        Show target = show;
        server.api("settings",null, model -> {
            if (show != target || dialog != null || options != null) return;
            if (model == null || model.optJSONObject("values") == null) {
                notice("Настройки недоступны · проверьте сервер");
                address(false);
                return;
            }
            new Settings(this,model).open(toggle);
        });
    }

    void skip() {
        hide.run();
        show.next();
        show.pause(false);
    }

    void resetHide() {
        main.removeCallbacks(hide);
        main.postDelayed(hide,6500);
    }

    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        if (show == null || dialog != null) return super.dispatchKeyEvent(e);
        int key = e.getKeyCode();
        if (options != null) {
            if (options.saving) return true;
            if (e.getAction() == KeyEvent.ACTION_DOWN && options.navigate(key)) return true;
            return super.dispatchKeyEvent(e);
        }
        boolean visible = controls.getVisibility() == View.VISIBLE;
        if (visible) {
            resetHide();
            if (key == KeyEvent.KEYCODE_DPAD_LEFT || key == KeyEvent.KEYCODE_DPAD_RIGHT) {
                if (e.getAction() == KeyEvent.ACTION_DOWN) {
                    int index = bar.indexOfChild(bar.getFocusedChild());
                    int step = key == KeyEvent.KEYCODE_DPAD_LEFT ? -1 : 1;
                    int count = bar.getChildCount();
                    bar.getChildAt((index + step + count) % count).requestFocus();
                }
                return true;
            }
        }
        if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
            switch(key) {
                case KeyEvent.KEYCODE_MEDIA_NEXT: skip(); return true;
                case KeyEvent.KEYCODE_MEDIA_PLAY:
                case KeyEvent.KEYCODE_MEDIA_PAUSE:
                case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
                    show.pause(key == KeyEvent.KEYCODE_MEDIA_PAUSE ||
                            (key == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE && !show.paused));
                    hide.run(); return true;
                case KeyEvent.KEYCODE_MENU: settings(null); return true;
                case KeyEvent.KEYCODE_DPAD_RIGHT:
                    if (!visible) { skip(); return true; }
                    break;
                case KeyEvent.KEYCODE_ENTER:
                case KeyEvent.KEYCODE_DPAD_CENTER:
                case KeyEvent.KEYCODE_DPAD_UP:
                case KeyEvent.KEYCODE_DPAD_DOWN:
                case KeyEvent.KEYCODE_DPAD_LEFT:
                    if (!visible) { menu(); return true; }
            }
        }
        return super.dispatchKeyEvent(e);
    }
}
