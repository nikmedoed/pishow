const get = selector => document.querySelector(selector);
const audio = get("audio");
const audioHint = get("#audio-hint");
let music = false;
let session = 0;
let retryTimer;
let waitingForTap = false;

function hint(message = "") {
    audioHint.textContent = message;
    audioHint.hidden = !message;
}

function retry(action) {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => {
        if (music) action();
    }, 5000);
}

function listenNow() {
    waitingForTap = false;
    const id = session;
    audio.play().then(() => {
        if (id === session) hint();
    }).catch(error => {
        if (id !== session) return;
        if (error.name === "NotAllowedError") {
            waitingForTap = true;
            hint("Your browser blocked autoplay. Tap the slideshow to start sound.");
        } else if (error.name !== "AbortError") {
            hint("Connecting to music again…");
            retry(reconnect);
        }
    });
}

function reconnect() {
    audio.load();
    listenNow();
}

async function setMusic(enabled) {
    music = enabled;
    const id = ++session;
    waitingForTap = false;
    clearTimeout(retryTimer);
    hint();
    audio.removeAttribute("src");
    audio.load();
    if (!enabled) return;
    try {
        const response = await fetch("/music/start", {
            method: "POST", headers: {"X-Pishow": "music"}, signal: AbortSignal.timeout(15000)
        });
        if (!response.ok) throw Error();
        const {stream} = await response.json();
        if (session !== id) return;
        const url = new URL("/stream.mp3", location.origin);
        url.port = "8000";
        audio.src = stream || url.href;
        listenNow();
    } catch {
        if (session === id) retry(() => setMusic(true));
    }
}

audio.onerror = audio.onended = () => {
    if (music && audio.hasAttribute("src")) retry(reconnect);
};
document.addEventListener("click", () => {
    if (music && audio.hasAttribute("src") && waitingForTap) {
        hint("Starting music…");
        listenNow();
        fetch("/music/start", {
            method: "POST", headers: {"X-Pishow": "music"}, signal: AbortSignal.timeout(15000)
        }).catch(() => {});
    }
});

const stage = get("main");
let current, pending, timer, preload;
let paused = new URLSearchParams(location.search).get("refresh") === "false";
let manual = false;

function prepare(data) {
    const frame = document.createElement("section");
    frame.className = "frame";
    const dynamic = data.video && data.dynamic;
    const back = document.createElement(dynamic ? "video" : "div");
    back.className = "back";
    if (dynamic) {
        back.muted = back.loop = back.playsInline = true;
        back.src = data.url;
    } else {
        back.style.backgroundImage = 'url("' + data.background + '")';
    }
    frame.append(back);
    let ready = Promise.resolve();
    if (data.url) {
        const media = document.createElement(data.video ? "video" : "img");
        if (data.video) {
            media.muted = media.controls = media.playsInline = media.loop = true;
            media.preload = "auto";
        }
        ready = new Promise(resolve => {
            const timeout = setTimeout(resolve, 12000);
            media.onload = media.onloadeddata = media.onerror = () => {
                clearTimeout(timeout);
                resolve();
            };
        });
        media.src = data.url;
        frame.append(media);
    }
    return ready.then(() => ({frame, data}));
}

function schedule(seconds) {
    clearTimeout(timer);
    clearTimeout(preload);
    if (paused) return;
    preload = setTimeout(load, Math.max(0, seconds * 1000 - 2000));
    timer = setTimeout(() => advance(false), seconds * 1000);
}

function load() {
    pending ??= fetch("/slide", {cache:"no-store", signal:AbortSignal.timeout(15000)})
        .then(response => response.json()).then(prepare).catch(() => null);
    return pending;
}

function show({frame, data}) {
    if (!data.modern) return location.replace("/");
    if (data.music !== music) setMusic(data.music);
    const old = current?.frame;
    old?.querySelectorAll("video").forEach(video => video.pause());
    current = {frame, data};
    stage.append(frame);
    frame.getBoundingClientRect();
    frame.classList.add("visible");
    if (old) setTimeout(() => old.remove(), 700);
    frame.querySelectorAll("video").forEach(video => {
        video.muted = !data.sound || video === frame.firstChild;
        video.play().catch(() => {
            video.muted = true;
            video.play().catch(() => {});
        });
    });
    get(".file-name").textContent = data.name || "";
    get(".counters").textContent = data.counter || "";
    schedule(data.seconds);
}

let advancing = false;
async function advance(clicked) {
    manual ||= clicked;
    if (advancing) return;
    advancing = true;
    const next = await load();
    advancing = false;
    if (paused && !manual) return;
    manual = false;
    pending = null;
    if (next) show(next);
    else schedule(5);
}

const pause = get("#pause");
pause.textContent = paused ? "Resume" : "Pause";
pause.onclick = event => {
    event.preventDefault();
    paused = !paused;
    pause.textContent = paused ? "Resume" : "Pause";
    schedule(current.data.seconds);
};
get("#next").onclick = event => {
    event.preventDefault();
    advance(true);
};
const initial = JSON.parse(get("#initial").textContent);
current = {data:initial};
if (initial.music) setMusic(true);
prepare(initial).then(first => {
    if (!current.frame) show(first);
});
