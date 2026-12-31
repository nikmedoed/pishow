from unittest.mock import AsyncMock

from starlette.testclient import TestClient

from main import app
from src.settings import device_queue_manager


def test_caption_modes():
    device = "lg-" + "c" * 32
    headers = {"X-Pishow-TV": device}
    with TestClient(app) as client:
        client.get("/tv/slide", headers=headers)
        for mode, expected in [("short", "sample photo"), ("full", "sample photo"), ("none", None)]:
            response = client.post("/tv/settings", headers=headers, data={"name_mode": mode, "photo_time": "15"})
            assert response.status_code == 200
            assert client.get("/tv/settings", headers=headers).json()["name_mode"] == mode
            name = client.get("/tv/slide", headers=headers).json()["name"]
            assert name == expected if mode != "full" else name.endswith(expected)


def test_packaged_tv(monkeypatch):
    start = AsyncMock()
    monkeypatch.setattr("src.routes.music.start_mpd", start)
    device = "lg-" + "a" * 32
    headers = {"Origin": "null", "X-Pishow-TV": device}
    with TestClient(app) as client:
        preflight = client.options("/tv/music", headers={
            "Origin": "null", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-pishow-tv,x-pishow",
        })
        assert preflight.status_code == 200
        assert client.get("/tv/slide").status_code == 400
        response = client.get("/tv/slide", headers=headers)
        assert response.headers["access-control-allow-origin"] == "null"
        assert response.json()["music"]
        assert client.get(response.json()["url"]).content == b"test-image"
        assert not client.cookies.get("device_id")
        assert client.post("/tv/music", headers=headers).status_code == 403
        headers["X-Pishow"] = "music"
        assert client.post("/tv/music?action=keep", headers=headers).status_code == 200
        start.assert_not_awaited()
        assert client.post("/tv/music", headers=headers).status_code == 200
        start.assert_awaited_once()
        device_queue_manager.update_device_info(device, mpd_music=False, photo_time=9)
        slide = client.get("/tv/slide", headers=headers).json()
        assert not slide["music"]
        assert slide["seconds"] == 9
        assert client.post("/tv/music", headers=headers).status_code == 403
        start.assert_awaited_once()
        assert "access-control-allow-origin" not in client.get("/admin", headers=headers).headers


def test_tv_settings_and_music_are_scoped(monkeypatch):
    pause = AsyncMock()
    monkeypatch.setattr("src.routes.music.pause_mpd", pause)
    first = {"X-Pishow-TV": "lg-" + "b" * 32}
    second = {"X-Pishow-TV": "lg-" + "c" * 32}
    with TestClient(app) as client:
        for headers in (first, second):
            client.get("/tv/slide", headers=headers)
        assert client.get("/tv/settings").status_code == 400
        assert client.get("/tv/settings", headers=first).json()["folders"]
        data = {"photo_time": "12", "show_names": "on", "show_counters": "on",
                "mpd_music": "on", "video_background": "video", "name": "Living room"}
        assert not client.post("/tv/settings", headers=first, data=data).json()["restart"]
        slide = client.get("/tv/slide", headers=first).json()
        assert slide["counter"] and slide["name"] and slide["dynamic"] and slide["seconds"] == 12
        assert client.get("/tv/slide", headers=second).json()["name"] is None
        data.update(collections=["/", "Trips"], sequential_mode="on")
        assert client.post("/tv/settings", headers=first, data=data).json()["restart"]
        assert client.get("/tv/settings", headers=first).json()["selected"] == ["/", "Trips"]
        assert client.get("/tv/settings", headers=second).json()["selected"] is None
        assert client.post("/tv/settings", headers=first, data={**data, "collection": "Trips"}).json()["restart"]
        assert client.get("/tv/settings", headers=first).json()["selected"] == ["Trips"]
        assert client.post("/tv/music?action=pause", headers=first).status_code == 403
        assert client.post("/tv/music?action=pause", headers={**first, "X-Pishow": "music"}).json()["paused"]
        pause.assert_awaited_once()
        assert 'name="modern_mode"' not in client.get("/admin/" + first["X-Pishow-TV"]).text


def test_browser_caption_checkbox():
    with TestClient(app) as client:
        client.get("/")
        for enabled in (True, False):
            form = {"caption_style": "short"}
            if enabled:
                form["show_names"] = "on"
            client.post("/go", data=form, follow_redirects=False)
            page = client.get("/go").text
            assert 'name="caption_style" value="short" checked' in page
            assert ('name="show_names" checked' in page) == enabled
            assert client.get("/slide").json()["name"] == ("sample photo" if enabled else None)


def test_tv_pcm(monkeypatch):
    import asyncio
    from unittest.mock import Mock

    device = "lg-" + "e" * 32
    process = Mock(returncode=None, communicate=AsyncMock())
    process.stdout.readexactly = AsyncMock(side_effect=[bytes(17640), asyncio.IncompleteReadError(b"", 17640)])
    spawn = AsyncMock(return_value=process)
    with TestClient(app) as client:
        client.get("/tv/slide", headers={"X-Pishow-TV": device})
        monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
        with client.websocket_connect("/tv/pcm", headers={"Origin": "file://com.pishow.tv"}) as socket:
            socket.send_text(device)
            assert socket.receive_bytes() == bytes(17640)
            assert socket.receive()["type"] == "websocket.close"
        process.kill.assert_called_once()
        process.communicate.assert_awaited_once()


def test_android_tv_registration_and_audio_settings():
    headers = {"X-Pishow-TV": "lg-" + "d" * 32, "User-Agent": "PiShow Android TV"}
    with TestClient(app) as client:
        client.get("/tv/slide", headers=headers)
        assert client.get("/tv/settings", headers=headers).json()["name"] == "PiShow Android TV"
        for sound in (True, False):
            form = {"name": "Projector", "mpd_music": "on", "video_sound": "on" if sound else "off"}
            assert client.post("/tv/settings", headers=headers, data=form).status_code == 200
            slide = client.get("/tv/slide", headers=headers).json()
            assert slide["music"] and slide["sound"] is sound
            assert client.get("/tv/settings", headers=headers).json()["name"] == "Projector"
