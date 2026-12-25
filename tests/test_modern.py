import asyncio
from unittest.mock import AsyncMock

import pytest
from starlette.testclient import TestClient

from main import app
from src.routes.music import ensure_playing


@pytest.mark.parametrize("state", ["pause", "play", "stop"])
def test_resume_preserves_queue(state):
    command = AsyncMock(return_value=[("playlistlength", "689"), ("state", state)])
    asyncio.run(ensure_playing(command))
    calls = [call.args[0] for call in command.await_args_list]
    assert calls == [
        "status", "repeat 1", "single 0", "random 0", "consume 0", "crossfade 3",
    ] + ([] if state == "play" else ["play"])


@pytest.mark.parametrize("source", ["for_all", "for_all.m3u", "main", None])
def test_seed_only_empty_queue(source):
    command = AsyncMock(side_effect=lambda name: {
        "status": [("playlistlength", "0"), ("state", "stop")],
        "listplaylists": [("playlist", source)] if source and source != "main" else [],
        'lsinfo ""': [("directory", "main")] if source == "main" else [],
    }.get(name, []))
    asyncio.run(ensure_playing(command))
    calls = [call.args[0] for call in command.await_args_list]
    if source in {"for_all", "for_all.m3u"}:
        assert calls[2:4] == [f'load "{source}"', "shuffle"]
    else:
        assert calls[2:5] == ['lsinfo ""', 'add "main"' if source else 'add "/"', "shuffle"]
    assert calls[-1] == "play"


def test_modern_device(monkeypatch):
    start = AsyncMock()
    monkeypatch.setattr("src.routes.music.start_mpd", start)
    headers = {"X-Pishow": "music"}
    with TestClient(app, headers={"user-agent": "Modern test"}) as client:
        assert 'http-equiv="refresh"' in client.get("/").text
        assert client.post("/music/start", headers=headers).status_code == 403
        client.post("/go", data={"mpd_music": "on"})
        assert not client.get("/slide").json()["music"]
        page = client.post("/go", data={"modern_mode": "on", "mpd_music": "on", "photo_time": 8})
        assert "/static/modern.js" in page.text
        assert client.get("/slide").json()["seconds"] == 8
        assert client.post("/music/start").status_code == 403
        start.assert_not_awaited()
        assert client.post("/music/start", headers=headers).status_code == 200
        start.assert_awaited_once()
        assert "/static/modern.js" not in client.get("/?legacy=1").text
        assert "/static/modern.js" not in client.get("/", headers={"user-agent": "iPad OS 9_3"}).text


@pytest.mark.parametrize("listeners, plugin", [(False, "httpd"), (True, "httpd"), (False, "alsa")])
def test_idle_pause_respects_listeners_and_outputs(monkeypatch, listeners, plugin):
    from contextlib import asynccontextmanager

    from src.routes import music

    command = AsyncMock(side_effect=lambda name: {
        "outputs": [("plugin", plugin), ("outputenabled", "1")],
        "status": [("state", "play")],
    }.get(name, []))

    @asynccontextmanager
    async def connect():
        yield command

    monkeypatch.setattr(music, "mpd_connection", connect)
    monkeypatch.setattr(music, "has_listeners", AsyncMock(return_value=listeners))
    asyncio.run(music.pause_if_idle(8000))
    assert ("pause 1" in [call.args[0] for call in command.await_args_list]) == (
        not listeners and plugin == "httpd"
    )


@pytest.mark.parametrize("sockets, expected", [
    (b"", False),
    (b"0 1658797 local peer timer:(persist,1min,0)\n", False),
    (b"0 0 local active-peer\n0 1658797 local peer timer:(persist,1min,0)\n", True),
])
def test_stream_listener_must_accept_data(monkeypatch, sockets, expected):
    from types import SimpleNamespace

    from src.routes.music import has_listeners

    process = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(sockets, b"")))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    assert asyncio.run(has_listeners(8000)) is expected
