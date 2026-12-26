(function () {
    "use strict";
    // webOS 3 uses Chromium 38. Keep this file ES5, including media.play().
    var stage = document.getElementById("stage");
    var status = document.getElementById("status");
    var caption = document.getElementById("caption");
    var note = document.getElementById("music");
    var form = document.querySelector("form");
    var ip = document.getElementById("ip-fields");
    var fields = ip.querySelectorAll("input:not(#port)");
    var domain = document.getElementById("domain");
    var portField = document.getElementById("port");
    var hostMode = document.getElementById("host-mode");
    var protocol = document.getElementById("protocol");
    var invalid = document.getElementById("invalid");
    protocol.onclick = function () {
        protocol.textContent = protocol.textContent === "HTTP" ? "HTTPS" : "HTTP";
    };
    function setHostMode(useDomain) {
        ip.hidden = useDomain;
        domain.hidden = !useDomain;
        hostMode.textContent = useDomain ? tvText("Домен") : "IP";
        hostMode.setAttribute("aria-label", hostMode.textContent + " · " + tvText("Переключить тип адреса"));
        invalid.textContent = "";
    }
    var ipv4Pattern = /^\d{1,3}(?:\.\d{1,3}){3}$/;
    hostMode.onclick = function () {
        var useDomain = domain.hidden;
        if (useDomain && (!domain.value || /^\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?$/.test(domain.value.trim()))) {
            var parts = Array.prototype.map.call(fields, function (field) { return field.value; });
            if (parts.every(function (part) { return part !== ""; })) {
                domain.value = parts.join(".") + ":" + (portField.value || "7777");
            }
        } else if (!useDomain) {
            var endpoint = domain.value.trim().split(":");
            if (ipv4Pattern.test(endpoint[0]) && endpoint.length <= 2) {
                var octets = endpoint[0].split(".");
                for (var i = 0; i < fields.length; i++) fields[i].value = octets[i];
                var port = endpoint[1] || (protocol.textContent === "HTTPS" ? "443" : "80");
                portField.value = port === "7777" ? "" : port;
            }
        }
        setHostMode(useDomain);
    };
    var server = localStorage.server || "";
    if (!localStorage.device) {
        var bytes = new Uint8Array(16);
        if (window.crypto && window.crypto.getRandomValues) {
            window.crypto.getRandomValues(bytes);
        } else {
            // This is an installation label, not an authentication token.
            for (var j = 0; j < bytes.length; j++) bytes[j] = Math.floor(Math.random() * 256);
        }
        var id = "lg-";
        for (var i = 0; i < bytes.length; i++) {
            id += ("0" + bytes[i].toString(16)).slice(-2);
        }
        localStorage.device = id;
    }

    function request(path, done, body) {
        var command = path.indexOf("music") === 0;
        var xhr = new XMLHttpRequest();
        xhr.open(command || body ? "POST" : "GET", server + "/tv/" + path);
        xhr.timeout = 15000;
        xhr.setRequestHeader("X-Pishow-TV", localStorage.device);
        if (command) xhr.setRequestHeader("X-Pishow", "music");
        xhr.onloadend = function () {
            var data = null;
            if (xhr.status === 200) {
                try { data = JSON.parse(xhr.responseText); }
                catch (error) { data = null; }
            }
            done(data);
        };
        if (body) xhr.setRequestHeader("Content-Type", "application/x-www-form-urlencoded");
        xhr.send(body || null);
    }

    function release(player) {
        player.pause();
        player.removeAttribute("src");
        player.load();
    }

    var listening = false, musicPaused = false;
    var controls = setupControls(request, {
        next: next,
        pause: pause,
        toggleMusic: toggleMusic,
        server: function () { return server; },
        hold: hold,
        resume: resume,
        apply: apply,
        address: address
    });
    var generation = 0;
    var retry, stalled;
    // webOS reserves the media player for video. Schedule stereo PCM independently.
    var context, socket, output;
    function disconnect() {
        if (socket) {
            socket.onmessage = socket.onclose = null;
            socket.close();
            socket = null;
        }
        if (output) output.disconnect();
        output = null;
    }

    function connect() {
        var token = ++generation;
        request("music", function (data) {
            if (generation !== token) return;
            if (!data) return retryMusic(tvText("MPD: сервер не запустил музыку"));
            var cursor = 0;
            try {
                if (!context) context = new (window.AudioContext || window.webkitAudioContext)();
                if (context.resume) context.resume();
                output = context.createGain();
                output.connect(context.destination);
                socket = new WebSocket(server.replace(/^http/, "ws") + "/tv/pcm");
            } catch (error) {
                return retryMusic(tvText("MPD: не удалось открыть аудиопоток"));
            }
            var channel = socket;
            channel.binaryType = "arraybuffer";
            channel.onopen = function () { channel.send(localStorage.device); };
            channel.onclose = function (event) {
                retryMusic(tvText("MPD: соединение закрыто (") + event.code + ")");
            };
            channel.onmessage = function (event) {
                var pcm = new Int16Array(event.data);
                var now = context.currentTime;
                if (cursor > now + 3) return;
                if (cursor <= now) cursor = now + 0.6;
                var buffer = context.createBuffer(2, pcm.length / 2, 44100);
                var left = buffer.getChannelData(0), right = buffer.getChannelData(1);
                for (var i = 0; i < left.length; i++) {
                    left[i] = pcm[i * 2] / 32768;
                    right[i] = pcm[i * 2 + 1] / 32768;
                }
                var source = context.createBufferSource();
                source.buffer = buffer;
                source.connect(output);
                source.start(cursor);
                cursor += buffer.duration;
                note.textContent = "";
                watchMusic();
            };
            watchMusic();
        });
    }

    function watchMusic() {
        clearTimeout(stalled);
        if (listening) stalled = setTimeout(function () { retryMusic(tvText("MPD: нет аудиоданных")); }, 35000);
    }

    function retryMusic(message) {
        if (!listening || retry) return;
        clearTimeout(stalled);
        disconnect();
        note.textContent = message + tvText(". Повтор через 5 с");
        retry = setTimeout(function () {
            retry = null;
            connect();
        }, 5000);
    }

    function toggleMusic() {
        if (!current || !musicAllowed(current.data)) return;
        if (musicPaused) {
            musicPaused = false;
            music(true);
        } else {
            musicPaused = true;
            music(false);
            request("music?action=pause", function (result) {
                if (!result && musicPaused) note.textContent = tvText("Не удалось приостановить MPD");
            });
        }
        controls.update(paused, musicPaused, true);
    }

    function music(enabled) {
        enabled = enabled && !musicPaused && !document.hidden;
        if (enabled === listening) return;
        listening = enabled;
        generation++;
        clearTimeout(retry);
        retry = null;
        clearTimeout(stalled);
        disconnect();
        note.textContent = "";
        if (enabled) connect();
    }

    var revision = 0;
    var current, pending, loading = false, due = false;
    var paused = false, advanceTimer, preloadTimer, videoTimer;
    function cancelTimers() {
        clearTimeout(advanceTimer);
        clearTimeout(preloadTimer);
        clearTimeout(videoTimer);
    }

    function schedule(seconds) {
        cancelTimers();
        if (paused || document.hidden) return;
        preloadTimer = setTimeout(load, Math.max(0, seconds * 1000 - 2000));
        advanceTimer = setTimeout(next, seconds * 1000);
    }

    function failed(message) {
        finishNext();
        refreshLoading = null;
        loading = due = false;
        status.textContent = message;
        schedule(5);
    }

    function load() {
        if (loading || pending) return;
        loading = true;
        var token = revision;
        request("slide", function (data) {
            if (token !== revision) return;
            if (!data) return failed(tvText("Нет связи с PiShow. Проверьте адрес в настройках."));
            if (!data.url) {
                music(data.music);
                return failed(tvText("Нет доступных файлов"));
            }
            var element = document.createElement(data.video ? "video" : "img");
            function ready() {
                if (token !== revision) return;
                if (refreshLoading) refreshLoading(data);
                refreshLoading = null;
                loading = false;
                pending = {data: data, element: element};
                if (due && !document.hidden && form.hidden) show();
            }
            // Never reserve the hardware decoder during prefetch.
            if (data.video) return ready();
            var timeout = setTimeout(broken, 15000);
            function cleanup() {
                clearTimeout(timeout);
                element.onload = element.onerror = null;
            }
            function broken() {
                cleanup();
                if (token !== revision) return;
                failed(tvText("Не удалось открыть фото"));
            }
            element.onerror = broken;
            element.onload = function () {
                cleanup();
                ready();
            };
            element.src = server + data.url;
        });
    }

    var loadingHint = document.getElementById("loading");
    var manual = false;
    function finishNext() {
        manual = false;
        loadingHint.hidden = true;
    }

    function next(clicked) {
        if (clicked === true) {
            manual = true;
            loadingHint.hidden = false;
            status.textContent = "";
        }
        cancelTimers();
        due = true;
        if (pending) show();
        else load();
    }

    function musicAllowed(data) {
        return data.music;
    }

    function video() {
        return current && current.data.video ? current.element : null;
    }

    function watchVideo() {
        clearTimeout(videoTimer);
        if (!paused && !document.hidden && form.hidden) {
            var element = video();
            var position = element.currentTime;
            videoTimer = setTimeout(function () {
                if (video() !== element) return;
                if (element.currentTime !== position) watchVideo();
                else {
                    status.textContent = tvText("Видео остановилось. Перехожу к следующему");
                    next();
                }
            }, 45000);
        }
    }

    function fitPhoto(image) {
        var ratio = image.naturalWidth / image.naturalHeight;
        var available = stage.clientWidth / stage.clientHeight || 16 / 9;
        var width = Math.min(100, 100 * ratio / available);
        var height = Math.min(100, 100 * available / ratio);
        image.style.width = width + "%";
        image.style.height = height + "%";
        image.style.left = (100 - width) / 2 + "%";
        image.style.top = (100 - height) / 2 + "%";
    }

    function frameFor(element, data) {
        var frame = document.createElement("div");
        frame.className = "frame";
        var back = document.createElement("div");
        back.className = "blur";
        var url = data.video ? data.background : data.url;
        if (url && (!data.video || url !== data.url)) {
            back.style.backgroundImage = 'url("' + (url.charAt(0) === "/" ? server : "") + url + '")';
        }
        frame.appendChild(back);
        if (data.video) {
            // Sample the active decoder at timeupdate rate. Keep the still underneath.
            var canvas = document.createElement("canvas");
            canvas.className = "blur";
            canvas.hidden = !data.dynamic;
            var context = canvas.getContext("2d");
            frame.appendChild(canvas);
            element.addEventListener("timeupdate", function paint() {
                if (canvas.hidden || !element.videoWidth || element.readyState < 2) return;
                try {
                    if (canvas.width !== 192) {
                        canvas.width = 192;
                        canvas.height = Math.max(1, Math.round(192 * element.videoHeight / element.videoWidth));
                    }
                    context.drawImage(element, 0, 0, canvas.width, canvas.height);
                } catch (error) {
                    canvas.hidden = true;
                    element.removeEventListener("timeupdate", paint);
                }
            });
        }
        if (!data.video) fitPhoto(element);
        frame.appendChild(element);
        return frame;
    }

    function showCaption(data) {
        var name = data.name || "";
        caption.textContent = name;
    }

    function setVideoSource(element, data, position) {
        var url = data.sound ? data.url : data.muted_url;
        if (!url) {
            release(element);
            status.textContent = tvText("Для видео без звука обновите сервер PiShow");
            schedule(3);
            return false;
        }
        element.defaultMuted = element.muted = !data.sound;
        element.onloadedmetadata = function () {
            if (position && video() === element) element.currentTime = position;
        };
        element.src = server + url;
        element.load();
        return true;
    }

    function show() {
        var animate = manual;
        manual = false;
        cancelTimers();
        due = false;
        var old = current && current.frame;
        if (video()) {
            video().onerror = video().onended = video().ontimeupdate = null;
            release(video());
            stage.removeChild(old);
            old = null;
        }
        current = pending;
        pending = null;
        var data = current.data;
        var element = current.element;
        music(musicAllowed(data));
        status.textContent = "";
        showCaption(data);
        document.getElementById("counter").textContent = data.counter || "";
        controls.update(paused, musicPaused, musicAllowed(data));
        current.frame = frameFor(element, data);
        stage.appendChild(current.frame);
        current.frame.getBoundingClientRect();
        current.frame.className = data.video ? "frame video-frame ready" :
            (animate ? "frame ready advance" : "frame ready");
        if (video()) {
            element.setAttribute("playsinline", "");
            element.onended = next;
            if (!loadingHint.hidden) {
                element.onloadeddata = function () {
                    if (video() === element && !due) finishNext();
                };
            }
            element.onerror = function () {
                if (!due) {
                    finishNext();
                    status.textContent = tvText("Не удалось открыть видео");
                    schedule(3);
                }
            };
            element.ontimeupdate = function () {
                if (due || paused || document.hidden) return;
                watchVideo();
                if (element.duration - element.currentTime < 2) load();
            };
            if (setVideoSource(element, data, 0)) {
                if (!paused) element.play();
                watchVideo();
            } else finishNext();
        } else {
            if (!loadingHint.hidden) {
                var shown = current;
                var finishPhoto = function () {
                    if (current === shown && !due) loadingHint.hidden = true;
                };
                shown.frame.addEventListener("transitionend", finishPhoto);
                setTimeout(finishPhoto, 750);
            }
            schedule(data.seconds);
        }
        if (old && data.video) stage.removeChild(old);
        else if (old) setTimeout(function () {
            if (old.parentNode === stage) stage.removeChild(old);
        }, 700);
    }

    function resume() {
        if (document.hidden || !form.hidden) return;
        if (current) music(musicAllowed(current.data));
        if (paused) return;
        status.textContent = "";
        if (due || !current) return next();
        if (video() && (video().error || video().ended)) return next();
        if (video()) {
            video().play();
            watchVideo();
        } else {
            schedule(current.data.seconds);
        }
    }

    document.addEventListener("visibilitychange", function () {
        if (!document.hidden) return resume();
        cancelTimers();
        music(false);
        if (video()) video().pause();
    });

    function probe(candidate, timeout, done) {
        var xhr = new XMLHttpRequest();
        xhr.open("GET", candidate + "/tv/settings");
        xhr.timeout = timeout;
        xhr.setRequestHeader("X-Pishow-TV", localStorage.device);
        xhr.onloadend = function () {
            var data;
            try { data = JSON.parse(xhr.responseText); } catch (error) { data = null; }
            done(!!data && ((xhr.status === 200 && Array.isArray(data.folders)) ||
                (xhr.status === 404 && xhr.responseText === "{}")));
        };
        xhr.send();
    }

    var connectionAttempt = 0;
    function connected(candidate) {
        connectionAttempt++;
        localStorage.server = candidate;
        localStorage.confirmedServer = candidate;
        var settings = controls.open();
        var changed = candidate !== server;
        form.hidden = true;
        if (candidate !== server || !current) {
            hold();
            music(false);
            if (video()) {
                video().onended = video().onerror = video().ontimeupdate = null;
                release(video());
            }
            stage.textContent = "";
            current = pending = null;
            revision++;
            loading = false;
            refreshLoading = null;
            server = candidate;
            next();
        } else resume();
        if (settings) {
            if (changed) controls.reload();
            else {
                var addressButton = document.getElementById("address");
                if (addressButton) addressButton.focus();
            }
        }
    }

    form.onsubmit = function (event) {
        event.preventDefault();
        var token = ++connectionAttempt;
        var host, port, portInput;
        if (domain.hidden) {
            var parts = [];
            for (var i = 0; i < fields.length; i++) {
                var part = fields[i].value.trim();
                if (!/^\d{1,3}$/.test(part) || Number(part) > 255) {
                    invalid.textContent = tvText("Введите четыре числа от 0 до 255");
                    fields[i].focus();
                    return;
                }
                parts.push(Number(part));
            }
            host = parts.join(".");
            port = portField.value.trim() || "7777";
            portInput = portField;
        } else {
            var endpoint = domain.value.trim().toLowerCase().split(":");
            host = endpoint[0];
            port = endpoint.length === 1 ? null : endpoint[1];
            portInput = domain;
            var labels = host.replace(/\.$/, "").split(".");
            if (endpoint.length > 2 || host.length > 253 || !labels.every(function (label) {
                return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label);
            })) {
                invalid.textContent = tvText("Введите доменное имя сервера");
                domain.focus();
                return;
            }
        }
        if (port !== null && (portInput.validity.badInput || !/^\d{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535)) {
            invalid.textContent = tvText("Введите порт от 1 до 65535");
            portInput.focus();
            return;
        }
        var candidate = protocol.textContent.toLowerCase() + "://" + host + (port === null ? "" : ":" + Number(port));
        invalid.textContent = tvText("Проверяю подключение…");
        probe(candidate, 4000, function (ok) {
            if (token !== connectionAttempt || form.hidden) return;
            if (ok) connected(candidate);
            else invalid.textContent = tvText("PiShow по этому адресу не отвечает. Проверьте адрес и порт.");
        });
    };

    function hold() {
        cancelTimers();
        if (video()) video().pause();
    }

    function pause(value) {
        paused = typeof value === "boolean" ? value : !paused;
        if (paused) {
            finishNext();
            due = false;
            hold();
        } else resume();
        controls.update(paused, musicPaused, current && musicAllowed(current.data));
    }

    var refreshLoading;
    function apply(model, restart) {
        var values = model.values;
        if (!values.mpd_music) {
            musicPaused = false;
            music(false);
        }
        function refresh(data) {
            var filename = data.filename || "";
            if (model.captionMode === 1) filename = filename.split(/[\\/]/).pop();
            data.name = values.show_names ? filename.replace(/\.[^.\\/]+$/, "") : null;
            data.counter = values.show_counters ? data.position : null;
            data.music = values.mpd_music;
            data.sound = values.video_sound;
            data.dynamic = values.video_background;
            if (!data.video) data.seconds = Number(model.seconds);
        }
        if (!restart && current) {
            if (loading) refreshLoading = refresh;
            var previousSound = current.data.sound;
            refresh(current.data);
            if (pending) refresh(pending.data);
            showCaption(current.data);
            document.getElementById("counter").textContent = current.data.counter || "";
            if (video()) {
                if (previousSound !== current.data.sound) {
                    if (!setVideoSource(video(), current.data, video().currentTime)) return;
                }
                var canvas = current.frame.querySelector("canvas");
                if (canvas) canvas.hidden = !values.video_background;
            }
            controls.update(paused, musicPaused, musicAllowed(current.data));
            resume();
            return;
        }
        revision++;
        refreshLoading = null;
        loading = paused = false;
        controls.update(false, musicPaused, false);
        pending = null;
        next();
    }

    function address() {
        connectionAttempt++;
        var url = document.createElement("a");
        if (server) url.href = server;
        else status.textContent = "";
        var parts = url.hostname.split(".");
        var useDomain = !!server && !ipv4Pattern.test(url.hostname);
        var savedPort = /:(\d+)$/.exec(server);
        protocol.textContent = url.protocol === "https:" ? "HTTPS" : "HTTP";
        for (var i = 0; i < fields.length; i++) {
            fields[i].value = server && !useDomain ? parts[i] : "";
        }
        domain.value = useDomain ? url.hostname + (savedPort ? savedPort[0] : "") : "";
        portField.value = savedPort && savedPort[1] !== "7777" ? savedPort[1] : "";
        setHostMode(useDomain);
        form.hidden = false;
        document.getElementById("cancel").hidden = !localStorage.confirmedServer;
        (useDomain ? domain : fields[server ? 3 : 0]).focus();
    }

    function discover() {
        var token = ++connectionAttempt;
        status.textContent = tvText("Ищу сервер PiShow…");
        probe(server, 2000, function (ok) {
            if (token !== connectionAttempt) return;
            if (ok) return connected(server);
            var match = /^http:\/\/(192\.168\.\d{1,3}\.|10\.\d{1,3}\.\d{1,3}\.|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.)/.exec(server);
            if (!match) return manualAddress();
            var host = 1, running = 0;
            function search() {
                if (token !== connectionAttempt) return;
                if (host > 254) {
                    if (!running) manualAddress();
                    return;
                }
                var candidate = "http://" + match[1] + host++ + ":7777";
                running++;
                probe(candidate, 1000, function (found) {
                    running--;
                    if (token !== connectionAttempt) return;
                    if (found) connected(candidate);
                    else search();
                });
            }
            for (var i = 0; i < 12; i++) search();
        });
    }

    function manualAddress() {
        address();
        invalid.textContent = tvText("PiShow не найден. Укажите адрес сервера.");
    }

    if (!server) address();
    else if (localStorage.confirmedServer === server) next();
    else discover();
}());
