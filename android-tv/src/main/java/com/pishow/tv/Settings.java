package com.pishow.tv;

import android.graphics.Typeface;
import android.text.InputType;
import android.text.TextUtils;
import android.view.*;
import android.widget.*;
import java.util.*;
import okhttp3.FormBody;
import org.json.*;

final class Settings {
    private static final int MINT = 0xff99efd5, WHITE = 0xfff1f6fc, MUTED = 0xffbbcede;
    private static final int INK = 0xff092d29, TILE = 0xff203449;
    private static final String[] MODES = {"none","short","full"};
    private static final String[] CAPTIONS = {"Скрыть","Только имя","Полный путь"};

    final MainActivity ui;
    final JSONObject model, flags;
    final List<View> actions = new ArrayList<>(), playback = new ArrayList<>();
    final List<View> folders = new ArrayList<>(), launch = new ArrayList<>();
    final Map<String, TextView> marks = new LinkedHashMap<>();
    final Set<String> selected = new LinkedHashSet<>();
    boolean defaults, saving, lastFolder;
    int mode;
    LinearLayout page;
    TextView status, count;

    Settings(MainActivity ui, JSONObject model) {
        this.ui = ui;
        this.model = model;
        flags = model.optJSONObject("values");
        mode = Math.max(0,Arrays.asList(MODES).indexOf(model.optString("name_mode")));
        defaults = model.isNull("selected");
        select(defaults);
    }

    static void put(JSONObject obj,String key,Object value) {
        try { obj.put(key,value); }
        catch (JSONException e) { throw new IllegalArgumentException(e); }
    }

    int dp(int n) { return ui.dp(n); }

    LinearLayout layout(boolean vertical) {
        LinearLayout line = new LinearLayout(ui);
        if (vertical) line.setOrientation(LinearLayout.VERTICAL);
        line.setGravity(Gravity.CENTER_VERTICAL);
        return line;
    }

    TextView text(String value,int size,int color) {
        TextView t = new TextView(ui);
        t.setText(value);
        t.setTextSize(size);
        t.setTextColor(color);
        t.setSingleLine();
        t.setEllipsize(TextUtils.TruncateAt.END);
        t.setGravity(Gravity.CENTER_VERTICAL);
        return t;
    }

    void flexible(LinearLayout parent,View child) {
        parent.addView(child,new LinearLayout.LayoutParams(0,-1,1));
    }

    void focusable(LinearLayout row,Runnable onClick) {
        row.setFocusable(true);
        row.setOnClickListener(v -> onClick.run());
        row.setPadding(dp(12),0,dp(12),0);
        row.setBackground(ui.fill(TILE));
        row.setOnFocusChangeListener((v,focused) -> {
            v.setBackground(ui.fill(focused ? MINT : TILE));
            if (focused && status != null)
                status.setText(v.getTag() instanceof String ? (String)v.getTag() : "");
            for (int i=0; i<row.getChildCount(); i++) {
                TextView t = (TextView)row.getChildAt(i);
                t.setTextColor(focused ? INK : (int)t.getTag());
            }
        });
    }

    TextView part(LinearLayout row,String title,int color,boolean stretch) {
        TextView t = text(title,15,color);
        t.setTag(color);
        if (stretch) flexible(row,t);
        else row.addView(t);
        return t;
    }

    LinearLayout button(String title,Runnable action) {
        LinearLayout row = layout(false);
        part(row,title,WHITE,true).setGravity(Gravity.CENTER);
        focusable(row,action);
        return row;
    }

    void action(LinearLayout strip,String title,Runnable run,boolean stretch) {
        LinearLayout item = button(title,run);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(stretch ? 0 : -2,-1,stretch ? 1 : 0);
        if (!actions.isEmpty()) params.leftMargin = dp(6);
        strip.addView(item,params);
        actions.add(item);
    }

    void open(String toggle) {
        if (toggle != null) {
            boolean on = !flags.optBoolean(toggle);
            put(flags,toggle,on);
            String title = "video_sound".equals(toggle) ? "Звук видео" : "Музыка";
            save(null,false,false,title + (on ? " · вкл" : " · выкл"));
            return;
        }
        ui.options = this;
        page = layout(true);
        page.setBackgroundColor(0xff0c1724);
        page.setPadding(dp(32),dp(8),dp(32),dp(16));
        LinearLayout header = layout(false);
        header.setBaselineAligned(false);
        TextView title = text("Настройки показа",25,WHITE);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(title);
        status = text("",14,MUTED);
        status.setEllipsize(TextUtils.TruncateAt.START);
        status.setGravity(Gravity.CENTER);
        header.setPadding(0,0,dp(112),0);
        flexible(header,status);
        page.addView(header,-1,dp(62));

        LinearLayout strip = layout(false);
        action(strip,"Сохранить",() -> save(null,false,true,"Сохранено"),false);
        action(strip,"Сохранить и выйти",() -> save(null,false,false,"Сохранено"),false);
        action(strip,"Отмена",this::cancel,false);
        action(strip,"Начать очередь заново",() -> save(null,true,true,"Очередь обновлена"),false);
        action(strip,"Сервер  ·  "+ui.server.base.replaceFirst("^https?://",""),() -> ui.address(false),true);
        page.addView(strip,-1,dp(38));

        LinearLayout body = layout(false);
        page.addView(body,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout left = column(body,"Воспроизведение",false);
        LinearLayout right = column(body,"Папки",true);
        option(left,"mpd_music","Фоновая музыка","Вкл","Выкл");
        input(left,"Время показа фото","seconds",true);
        option(left,"only_photo","Только фотографии","Вкл","Выкл");
        option(left,"sequential_mode","Порядок","По порядку","Случайный");
        TextView caption = setting(left,"Имена файлов",CAPTIONS[mode]);
        ((View)caption.getParent()).setOnClickListener(v -> {
            mode = (mode+1)%3;
            put(model,"name_mode",MODES[mode]);
            caption.setText(CAPTIONS[mode]);
            put(flags,"show_names",mode!=0);
        });
        option(left,"show_counters","Счётчик кадров","Вкл","Выкл");
        option(left,"video_sound","Звук видео","Вкл","Выкл");
        option(left,"dynamic","Фон видео","Живой","Статичный");
        input(left,"Имя устройства","name",false);
        library(right);
        ui.root.addView(page);
        // Scale the existing stage without detaching either decoder surface.
        ui.stage.setPivotX(0);
        ui.stage.setPivotY(0);
        float scale = Math.min((float)dp(96)/ui.stage.getWidth(), (float)dp(54)/ui.stage.getHeight());
        ui.stage.setScaleX(scale);
        ui.stage.setScaleY(scale);
        ui.stage.setTranslationX(ui.root.getWidth()-dp(128));
        ui.stage.setTranslationY(dp(10));
        ui.stage.bringToFront();
        playback.get(0).requestFocus();
    }

    LinearLayout column(LinearLayout body,String title,boolean library) {
        LinearLayout col = layout(true);
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(0,-1,library ? 53 : 47);
        if (library) size.leftMargin = dp(18);
        body.addView(col,size);
        LinearLayout heading = layout(false);
        TextView label = text(title,17,MINT);
        label.setTypeface(Typeface.DEFAULT_BOLD);
        flexible(heading,label);
        if (library) {
            count = text("",14,MUTED);
            heading.addView(count);
        }
        col.addView(heading,-1,dp(36));
        ScrollView scroll = new ScrollView(ui);
        scroll.setFocusable(false);
        scroll.setVerticalScrollBarEnabled(library);
        col.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout list = layout(true);
        scroll.addView(list);
        return list;
    }

    void addRow(LinearLayout column,View line) {
        int height = Math.max(dp(36),(ui.root.getHeight()-dp(152))/9);
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(-1,height-dp(4));
        size.bottomMargin = dp(4);
        column.addView(line,size);
    }

    TextView setting(LinearLayout list,String title,String value) {
        LinearLayout row = layout(false);
        part(row,title,WHITE,true);
        TextView state = part(row,value,MINT,false);
        state.setMaxWidth(dp(180));
        state.setPadding(dp(8),0,0,0);
        focusable(row,() -> {});
        playback.add(row);
        addRow(list,row);
        return state;
    }

    void option(LinearLayout list,String key,String title,String yes,String no) {
        JSONObject source = key.equals("dynamic") ? model : flags;
        TextView state = setting(list,title,source.optBoolean(key) ? yes : no);
        ((View)state.getParent()).setOnClickListener(v -> {
            boolean enabled = !source.optBoolean(key);
            put(source,key,enabled);
            state.setText(enabled ? yes : no);
        });
    }

    void input(LinearLayout list,String title,String key,boolean numeric) {
        String suffix = numeric ? " с" : "";
        TextView value = setting(list,title,model.optString(key,"")+suffix);
        ((View)value.getParent()).setOnClickListener(v -> {
            LinearLayout box = ui.panel(title);
            EditText field = ui.field(box,model.optString(key,""),numeric ? "Минимум 5 секунд" : "Android TV");
            if (numeric) field.setInputType(InputType.TYPE_CLASS_NUMBER);
            TextView done = ui.button(box,"Готово",() -> {
                String result = field.getText().toString().trim();
                if (numeric) {
                    try {
                        if (Integer.parseInt(result)<5) throw new NumberFormatException();
                    } catch (NumberFormatException invalid) {
                        field.setError("Укажите время от 5 секунд");
                        return;
                    }
                }
                put(model,key,result);
                value.setText(result+suffix);
                ui.dialog.dismiss();
            });
            field.setOnEditorActionListener((t,action,event) -> { done.performClick(); return true; });
            field.requestFocus();
        });
    }

    void select(boolean useDefaults) {
        defaults = useDefaults;
        selected.clear();
        JSONArray ids = model.optJSONArray(defaults ? "defaults" : "selected");
        if (ids != null) for (int i=0;i<ids.length();i++) selected.add(ids.optString(i));
    }

    void paint() {
        count.setText(defaults ? "По умолчанию" : "Выбрано  ·  "+selected.size());
        marks.forEach((id,mark) -> mark.setText(selected.contains(id) ? "✓" : "○"));
    }

    void library(LinearLayout list) {
        LinearLayout reset = button("Вернуть папки по умолчанию",() -> {
            select(true);
            paint();
        });
        addRow(list,reset);
        folders.add(reset);
        JSONArray items = model.optJSONArray("folders");
        Map<String,Integer> sizes = new LinkedHashMap<>();
        if (items != null) for (int i=0;i<items.length();i++) {
            JSONObject item = items.optJSONObject(i);
            sizes.put(item.optString("id"),item.optInt("count"));
        }
        for (String id : FolderTree.ordered(sizes.keySet())) {
            LinearLayout line = layout(false);
            LinearLayout choice = layout(false);
            int depth = FolderTree.depth(id);
            if (depth > 0) {
                TextView branch = text("└",16,MUTED);
                branch.setGravity(Gravity.CENTER);
                branch.setPadding(dp(Math.min(depth-1,4)*14),0,dp(5),0);
                line.addView(branch);
            }
            TextView mark = part(choice,"",MINT,false);
            mark.setWidth(dp(22));
            marks.put(id,mark);
            part(choice,FolderTree.name(id),WHITE,true);
            part(choice,"  "+sizes.get(id),MUTED,false);
            choice.setTag(id);
            choice.setContentDescription(id);
            focusable(choice,() -> {
                defaults = false;
                if (!selected.add(id)) selected.remove(id);
                paint();
            });
            flexible(line,choice);
            LinearLayout play = button("▶  Показ",() -> save(id,false,false,"Показ папки"));
            play.setTag(id);
            LinearLayout.LayoutParams bounds = new LinearLayout.LayoutParams(dp(96),-1);
            bounds.leftMargin = dp(5);
            line.addView(play,bounds);
            folders.add(choice);
            launch.add(play);
            addRow(list,line);
        }
        paint();
    }

    // Match the visible row across independently scrolled columns.
    void across(View active,List<View> targets) {
        int[] pos = new int[2];
        active.getLocationInWindow(pos);
        int y = pos[1];
        int distance = Integer.MAX_VALUE;
        View nearest = targets.get(0);
        for (View target : targets) {
            target.getLocationInWindow(pos);
            int delta = Math.abs(pos[1]-y);
            if (delta < distance) {
                nearest = target;
                distance = delta;
            }
        }
        nearest.requestFocus();
    }

    boolean navigate(int key) {
        boolean horizontal = key==KeyEvent.KEYCODE_DPAD_LEFT || key==KeyEvent.KEYCODE_DPAD_RIGHT;
        if (!horizontal && key!=KeyEvent.KEYCODE_DPAD_UP && key!=KeyEvent.KEYCODE_DPAD_DOWN) return false;
        int step = key==KeyEvent.KEYCODE_DPAD_UP || key==KeyEvent.KEYCODE_DPAD_LEFT ? -1 : 1;
        View active = page.findFocus();
        int top = actions.indexOf(active);
        if (top>=0) {
            if (horizontal) actions.get(Math.floorMod(top+step,actions.size())).requestFocus();
            else if (step>0) (lastFolder ? folders : playback).get(0).requestFocus();
            return true;
        }
        boolean play = launch.contains(active);
        lastFolder = play || folders.contains(active);
        List<View> column = lastFolder ? folders : playback;
        int row = play ? launch.indexOf(active)+1 : column.indexOf(active);
        if (row<0) { playback.get(0).requestFocus(); return true; }
        if (horizontal) {
            if (!lastFolder && step>0) across(active,folders);
            else if (play && step<0) folders.get(row).requestFocus();
            else if (lastFolder && !play && step<0) across(active,playback);
            else if (lastFolder && !play && step>0 && row>0) launch.get(row-1).requestFocus();
        } else if (row+step<0) actions.get(0).requestFocus();
        else if (row+step<column.size()) {
            if (play && row+step>0) launch.get(row+step-1).requestFocus();
            else column.get(row+step).requestFocus();
        }
        return true;
    }

    void cancel() {
        if (!saving) close();
    }

    void close() {
        ui.options = null;
        ui.root.removeView(page);
        ui.stage.setScaleX(1);
        ui.stage.setScaleY(1);
        ui.stage.setTranslationX(0);
        ui.stage.setTranslationY(0);
        ui.metadata.bringToFront();
        ui.message.bringToFront();
        ui.controls.bringToFront();
    }

    void save(String quick,boolean restart,boolean stay,String success) {
        if (saving) return;
        FormBody.Builder form = new FormBody.Builder();
        if (quick != null) form.add("collection",quick);
        else if (!defaults) {
            if (selected.isEmpty()) {
                if (status != null) status.setText("Выберите папку или верните выбор сервера");
                return;
            }
            for (String id : selected) form.add("collections",id);
        }
        if (restart) form.add("restart","1");
        form.add("name",model.optString("name","")).add("photo_time",model.optString("seconds"));
        form.add("name_mode",MODES[mode]);
        if (model.optBoolean("dynamic")) form.add("video_background","video");
        for (Iterator<String> keys = flags.keys(); keys.hasNext();) {
            String key = keys.next();
            if (flags.optBoolean(key)) form.add(key,"on");
        }
        // The editor stays open while the next slide may still be loading.
        final JSONObject saved;
        try { saved = new JSONObject(model.toString()); }
        catch (JSONException e) { throw new IllegalStateException(e); }
        saving = true;
        if (status != null) status.setText("Сохранение…");
        ui.server.api("settings",form.build(), result -> {
            saving = false;
            if (result == null) {
                if (status != null) status.setText("Не удалось сохранить. Попробуйте ещё раз");
                else ui.notice("Не удалось сохранить настройки");
                return;
            }
            if (result.optBoolean("restart")) {
                ui.show.close();
                ui.show = new Show(ui,ui.server);
            } else ui.show.settings(saved);
            if (stay) status.setText(success);
            else {
                if (page != null) close();
                ui.notice(success);
            }
        });
    }
}
