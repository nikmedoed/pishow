function setupControls(request, player) {
    "use strict";
    function get(id) { return document.getElementById(id); }
    var bar = document.querySelector("nav");
    var panel = document.querySelector("aside");
    var address = document.querySelector("form");
    var list = get("list");
    var notice = get("notice");
    var folders = get("folders");
    var hideTimer, model, saving = false, session = 0;
    var labels = {
        mpd_music: tvText("Фоновая музыка MPD"),
        only_photo: tvText("Только фотографии"),
        sequential_mode: tvText("Порядок"),
        show_names: tvText("Имена файлов"),
        show_counters: tvText("Счётчик кадров"),
        video_sound: tvText("Звук видео"),
        video_background: tvText("Фон видео"),
    };

    function hide() {
        clearTimeout(hideTimer);
        bar.hidden = true;
        document.body.className = "";
    }

    function reveal() {
        if (!panel.hidden || !address.hidden) return;
        clearTimeout(hideTimer);
        if (bar.hidden) {
            bar.hidden = false;
            document.body.className = "toolbar";
            get("pause").focus();
        }
        hideTimer = setTimeout(hide, 5000);
    }

    function update(paused, silent, available) {
        if (!available && document.activeElement === get("sound")) get("pause").focus();
        get("paused").hidden = !paused;
        get("pause").textContent = paused ? tvText("Продолжить") : tvText("Пауза");
        get("sound").hidden = !available;
        get("sound").textContent = silent ? tvText("Музыка · играть") : tvText("Музыка · пауза");
    }

    function row(container) {
        var line = document.createElement("div");
        line.className = "row";
        (container || list).appendChild(line);
        return line;
    }

    function button(line, text, action) {
        var item = document.createElement("button");
        var value = document.createElement("strong");
        item.appendChild(value);
        item.appendChild(document.createTextNode(text));
        item.onclick = action;
        line.appendChild(item);
        return value;
    }

    function field(text, key, type) {
        var line = row();
        var label = document.createElement("label");
        label.textContent = text;
        var input = document.createElement("input");
        input.type = type;
        input.value = model[key];
        input.id = key;
        label.htmlFor = key;
        if (type === "number") input.min = 5;
        input.oninput = function () { model[key] = input.value; };
        line.appendChild(label);
        line.appendChild(input);
    }

    function toggle(key) {
        var value = button(row(), labels[key], function () {
            model.values[key] = !model.values[key];
            paint();
        });
        function paint() {
            var enabled = model.values[key];
            value.parentNode.setAttribute("aria-pressed", String(enabled));
            if (key === "sequential_mode") value.textContent = enabled ? tvText("По порядку") : tvText("Случайный");
            else if (key === "video_background") value.textContent = enabled ? tvText("Живой") : tvText("Статичный");
            else value.textContent = enabled ? tvText("Вкл") : tvText("Выкл");
        }
        paint();
    }

    function countFolders() {
        get("selected").textContent = model.selected ? tvText("Выбрано ") + model.selected.length : tvText("По умолчанию");
    }

    function folder(item) {
        var line = row(folders);
        var parts = item.id.split("/");
        line.style.marginLeft = Math.min(3, parts.length - 1) * 20 + "px";
        var name = item.id === "/" ? tvText("Корневая папка") : parts[parts.length - 1];
        line.title = item.id;
        var value = button(line, name + "  ·  " + item.count, function () {
            var ids = (model.selected || model.defaults).slice();
            var index = ids.indexOf(item.id);
            if (index < 0) ids.push(item.id);
            else ids.splice(index, 1);
            model.selected = ids;
            paint();
            countFolders();
        });
        function paint() {
            var selected = (model.selected || model.defaults).indexOf(item.id) >= 0;
            value.textContent = selected ? "✓" : "○";
            value.parentNode.setAttribute("aria-pressed", String(selected));
        }
        paint();
        button(line, tvText("Запустить"), function () { save(item.id); });
    }

    function renderFolders() {
        folders.textContent = "";
        countFolders();
        button(row(folders), tvText("Вернуть папки по умолчанию"), function () {
            model.selected = null;
            renderFolders();
            folders.querySelector("button").focus();
        });
        model.folders.forEach(folder);
    }

    function render() {
        notice.textContent = "";
        toggle("mpd_music");
        field(tvText("Время показа фото, сек."), "seconds", "number");
        Object.keys(labels).forEach(function (key) {
            if (key === "video_sound") {
                var heading = document.createElement("label");
                heading.className = "group";
                heading.textContent = tvText("Видео");
                row().appendChild(heading);
            }
            if (key === "show_names") {
                var modes = [tvText("Скрыть"), tvText("Только имя"), tvText("Полный путь")];
                var nameMode = button(row(), labels[key], function () {
                    model.captionMode = (model.captionMode + 1) % modes.length;
                    model.values.show_names = !!model.captionMode;
                    nameMode.textContent = modes[model.captionMode];
                });
                nameMode.textContent = modes[model.captionMode];
            } else if (key !== "mpd_music") toggle(key);
        });
        field(tvText("Имя устройства"), "name", "text");

        renderFolders();
        list.scrollTop = folders.scrollTop = 0;
        if (address.hidden) list.querySelector("button").focus();
    }

    function open() {
        hide();
        document.body.classList.add("preview");
        panel.hidden = false;
        get("address").textContent = tvText("Адрес сервера") + " · " + player.server();
        model = null;
        column = list;
        folders.textContent = "";
        list.textContent = "";
        notice.textContent = tvText("Загрузка…");
        setSaveDisabled(true);
        get("back").focus();
        var token = ++session;
        request("settings", function (data) {
            if (token !== session) return;
            if (!data) {
                notice.textContent = tvText("Настройки недоступны. Проверьте подключение и версию сервера.");
                return;
            }
            model = data;
            model.captionMode = data.name_mode === "none" ? 0 : data.name_mode === "short" ? 1 : 2;
            model.values.video_background = data.dynamic;
            setSaveDisabled(false);
            render();
        });
    }

    function setSaveDisabled(disabled) {
        ["save", "done", "restart"].forEach(function (id) { get(id).disabled = disabled; });
    }

    function leave() {
        panel.hidden = true;
        document.body.classList.remove("preview");
    }

    function save(quick, restart, stay) {
        if (saving || !model) return;
        if (!/^\d+$/.test(model.seconds) || Number(model.seconds) < 5) {
            notice.textContent = tvText("Укажите время показа от 5 секунд.");
            get("seconds").focus();
            return;
        }
        if (!quick && model.selected && !model.selected.length) {
            notice.textContent = tvText("Выберите папку или верните папки по умолчанию.");
            return;
        }
        var body = ["name=" + encodeURIComponent(model.name), "photo_time=" + model.seconds];
        body.push("name_mode=" + ["none", "short", "full"][model.captionMode]);
        Object.keys(model.values).forEach(function (key) {
            if (model.values[key]) body.push(key + (key === "video_background" ? "=video" : "=on"));
        });
        if (quick) body.push("collection=" + encodeURIComponent(quick));
        else (model.selected || []).forEach(function (id) { body.push("collections=" + encodeURIComponent(id)); });
        if (restart) body.push("restart=1");
        saving = true;
        notice.textContent = tvText("Сохранение…");
        request("settings", function (result) {
            saving = false;
            if (!result) {
                notice.textContent = tvText("Не удалось сохранить. Попробуйте ещё раз.");
                return;
            }
            if (!stay) leave();
            else notice.textContent = tvText("Сохранено");
            player.apply(model, result.restart);
        }, body.join("&"));
    }

    function back() {
        if (saving) return;
        session++;
        leave();
    }

    function move(container, direction) {
        var items = container.querySelectorAll("button:not([hidden]):not(:disabled), input");
        items = Array.prototype.filter.call(items, function (item) { return item.offsetWidth > 0; });
        var index = items.indexOf(document.activeElement);
        var target = items[index + direction];
        if (target) target.focus();
    }

    var footer = panel.querySelector("footer");
    var column = list;
    function navigate(key) {
        var active = document.activeElement;
        var horizontal = key === 37 || key === 39;
        var direction = key === 37 || key === 38 ? -1 : 1;
        if (footer.contains(active)) {
            if (horizontal) move(footer, direction);
            else if (model && key === 40) {
                var rows = column.children;
                rows[direction > 0 ? 0 : rows.length - 1].querySelector("button,input").focus();
            }
            return;
        }
        column = folders.contains(active) ? folders : list;
        var line = active.parentNode;
        var index = Array.prototype.indexOf.call(column.children, line);
        if (index < 0) return;
        if (horizontal) {
            if (column === folders && key === 39 && active.nextElementSibling) {
                return active.nextElementSibling.focus();
            }
            if (column === folders && key === 37 && active.previousElementSibling) {
                return active.previousElementSibling.focus();
            }
            if (key === 39 && column === list) column = folders;
            else if (key === 37 && column === folders) column = list;
            else return;
            index = Math.min(index, column.children.length - 1);
        } else index += direction;
        var target = column.children[index];
        if (!horizontal && target && !target.querySelector("button,input")) {
            target = column.children[index + direction];
        }
        if (!target) {
            if (key === 38) get("save").focus();
            return;
        }
        var button = target.querySelector("button,input");
        if (!horizontal && active.previousElementSibling && target.children.length === 2 &&
                column === folders) button = target.lastElementChild;
        if (button) button.focus();
    }

    function closeAddress() {
        if (get("cancel").hidden) return;
        address.hidden = true;
        var addressButton = get("address");
        if (addressButton) addressButton.focus();
    }

    get("cancel").onclick = closeAddress;
    get("address").onclick = function () {
        if (!saving) player.address();
    };
    get("pause").onclick = function () { player.pause(); };
    get("next").onclick = function () { player.next(true); };
    get("sound").onclick = player.toggleMusic;
    get("settings").onclick = open;
    get("back").onclick = back;
    get("save").onclick = function () { save(null, false, true); };
    get("done").onclick = function () { save(); };
    get("restart").onclick = function () { save(null, true, true); };
    bar.onclick = reveal;
    document.getElementById("stage").onclick = reveal;

    document.onkeydown = function (event) {
        var key = event.key === "Enter" || event.keyIdentifier === "Enter" ? 13 : event.keyCode;
        var exit = key === 461 || key === 27 || event.key === "BrowserBack";
        var arrow = key >= 37 && key <= 40;
        if (event.repeat && (!bar.hidden && key === 13 || (bar.hidden && arrow))) return event.preventDefault();
        if (!address.hidden) {
            if (exit) closeAddress();
            else if (key === 13 && document.activeElement.tagName === "BUTTON") document.activeElement.click();
            else if (arrow && (key === 38 || key === 40 || document.activeElement.tagName !== "INPUT")) {
                move(address, key === 38 || key === 37 ? -1 : 1);
            } else return;
        } else if (!panel.hidden) {
            if (saving) return event.preventDefault();
            if (exit) back();
            else if (document.activeElement.tagName === "INPUT" && key !== 38 && key !== 40) return;
            else if (arrow) navigate(key);
            else if (key === 13) document.activeElement.click();
            else return;
        } else if (exit) {
            if (event.repeat) return event.preventDefault();
            if (!bar.hidden) hide();
            else window.close();
        } else if (bar.hidden && (arrow || key === 13)) {
            if (key === 39) player.next(true);
            else reveal();
        } else if (key === 19 || key === 415) player.pause(key === 19);
        else if (key === 417) player.next(true);
        else if (!bar.hidden && (arrow || key === 13)) {
            reveal();
            if (key === 37 || key === 39) move(bar, key === 37 ? -1 : 1);
            else if (key === 13) document.activeElement.click();
        } else return;
        event.preventDefault();
    };
    return {update: update, reload: open, open: function () { return !panel.hidden; }};
}
