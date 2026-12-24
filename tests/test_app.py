from unittest.mock import Mock

from starlette.testclient import TestClient

from main import app
from src.media import MediaDict, MediaFile
from src.settings import device_queue_manager


def test_legacy_slideshow(monkeypatch):
    with TestClient(app, headers={"user-agent": "Mozilla/5.0 (iPad; CPU OS 9_3_5 like Mac OS X)"}) as c:
        page = c.get("/")
        assert 'http-equiv="refresh"' in page.text
        assert "/media/sample%20photo.jpg" in page.text
        assert "iphone-inline-video.min.js" in page.text
        assert '<a href="/?refresh=false">' in page.text
        assert '<a href="/">' in page.text
        assert c.cookies["device_id"]
        save = Mock()
        monkeypatch.setattr(device_queue_manager, "_save_devices_info", save)
        assert 'http-equiv="refresh"' not in c.get("/?refresh=false").text
        save.assert_not_called()
        assert c.get("/media/sample%20photo.jpg", headers={"Range": "bytes=0-3"}).content == b"test"
        assert c.get("/media/absent.jpg").status_code == 404
        for path in ["/go", "/admin", "/admin/" + c.cookies["device_id"], "/static/old.css", "/health"]:
            assert c.get(path).status_code == 200


def test_restart():
    with TestClient(app) as c:
        assert "iphone-inline-video.min.js" not in c.get("/").text
        assert c.post("/admin/upload", files={"files": ("../outside.jpg", b"bad")}).status_code == 400


def test_media_recovery(tmp_path):
    root = tmp_path / "disk"
    raw = root / "uploaded_raw"
    media = MediaDict(root, ".background.jpg", raw)
    assert not media.synced and not media.photo_keys
    raw.mkdir(parents=True)
    (root / ".sync").mkdir()
    for name in ["uploaded_raw/raw.jpg", ".sync/private.jpg", "v.background.jpg", "photo.jpg"]:
        (root / name).touch()
    assert len(media.sync_files()) == 1
    assert len(media) == 1
    (root / "photo.jpg").unlink()
    media.sync_files()
    assert not media


def test_video_only_selection_in_photo_mode(tmp_path):
    from src.queue import DeviceQueue

    (tmp_path / "other.jpg").touch()
    (tmp_path / "clip.mp4").touch()
    media = MediaDict(tmp_path)
    queue = DeviceQueue("photos", media, tmp_path, active_keys_getter=lambda: media.video_keys)
    assert queue.get_next(only_photo=True) is None
    assert not queue.queue


def test_inline_video(monkeypatch):
    from src.routes import old

    video = MediaFile("clip.mp4", "clip.mp4", is_video=True, duration=12)
    monkeypatch.setattr(device_queue_manager, "get_next", lambda _: video)
    monkeypatch.setattr(old, "get_static_background_path", lambda _: "/poster.jpg")
    with TestClient(app) as c:
        page = c.get("/", headers={"user-agent": "iPad; CPU OS 9_3_5"}).text
        assert 'id="main-video"' in page and "webkit-playsinline" in page
        assert 'http-equiv="refresh" content="15"' in page
        assert "enableInlineVideo(video" in page


def test_slideshow_without_javascript(monkeypatch):
    from src.routes import old

    slides = iter(
        [
            MediaFile("first.jpg", "first.jpg"),
            MediaFile("clip.mp4", "clip.mp4", is_video=True, duration=12),
            MediaFile("last.jpg", "last.jpg"),
        ]
    )
    monkeypatch.setattr(device_queue_manager, "get_next", lambda _: next(slides))
    monkeypatch.setattr(old, "get_static_background_path", lambda _: "/poster.jpg")
    # TestClient never runs scripts. Follow each HTML refresh as a legacy browser would.
    with TestClient(app, headers={"user-agent": "LegacyTV"}) as client:
        for filename in ("first.jpg", "clip.mp4", "last.jpg"):
            html = client.get("/").text
            assert "<script" not in html
            assert f'src="/media/{filename}"' in html
            assert '<meta http-equiv="refresh" content="15">' in html


def test_batched_changes():
    from threading import Event

    from watchdog.events import FileCreatedEvent, FileMovedEvent

    from src.settings import MEDIA_DIR, UPLOADED_RAW_DIR
    from src.utils.watchdg import MediaFolderHandler

    pending = Event()
    handler = MediaFolderHandler(pending)
    handler.dispatch(FileCreatedEvent(str(UPLOADED_RAW_DIR / "photo.jpg")))
    assert not pending.is_set()
    for i in range(100):
        handler.dispatch(FileCreatedEvent(str(MEDIA_DIR / f"{i}.jpg")))
    assert pending.is_set()
    pending.clear()
    handler.dispatch(FileMovedEvent(str(UPLOADED_RAW_DIR / "photo.jpg"), str(MEDIA_DIR / "photo.jpg")))
    assert pending.is_set()


def test_prefetch_limit(tmp_path, monkeypatch):
    from src.queue import DeviceQueue

    for i in range(100):
        (tmp_path / f"{i}.mp4").touch()
    media = MediaDict(tmp_path)
    queue = DeviceQueue("preview", media, tmp_path)
    prepare = Mock(side_effect=media.get)
    monkeypatch.setattr(media, "ensure_metadata", prepare)
    monkeypatch.setattr(queue, "_ensure_video_background", Mock())
    queue._prefetch_next()
    queue._prefetch_thread.join(timeout=2)
    assert prepare.call_count == 3
    assert len(queue.queue) == 100


def test_forms_and_actions():
    with TestClient(app, headers={"user-agent": "Form tests"}, follow_redirects=False) as client:
        client.get("/")
        key = client.cookies["device_id"]
        assert client.post("/go", data={"photo_time": "oops"}).status_code == 422
        assert client.post("/go/quick_start").status_code == 422
        response = client.post(
            "/go", data={"photo_time": "2", "only_photo": "on", "name": "TV", "collections": ["a", "b"]}
        )
        assert response.status_code == 303 and response.headers["location"] == "/"
        info = device_queue_manager.get_device_info(key)
        assert info.photo_time == 5 and info.only_photo and info.name == "TV"
        assert len(info.collections) == 2
        assert client.post("/go/reset").status_code == 303
        assert info.collections is None
        assert client.post("/go/quick_start", data={"collection": "a"}).status_code == 303
        assert len(info.collections) == 1
        assert (
            client.post("/admin/" + key, data={"name": "iPad", "video_background": "video"}).status_code
            == 303
        )
        assert info.name == "iPad" and info.video_background and not info.only_photo
        assert (
            client.post("/admin/" + key + "/collections/quick", data={"collection": "b"}).status_code == 303
        )
        assert client.post("/admin/" + key + "/collections/reset").status_code == 303
        assert client.get("/admin/conversion/status").status_code == 200
        assert client.post("/pause").json()["redirect_url"] == "/?refresh=false"
        assert client.post("/next").json()["redirect_url"] == "/"
        assert client.post("/admin/clear_queue", data={"device_id": key}).status_code == 303
        assert client.post("/admin/delete_device", data={"device_id": key}).status_code == 303
        assert key not in device_queue_manager.devices_info


def test_upload(monkeypatch, tmp_path):
    from src.routes import admin

    monkeypatch.setattr(admin, "UPLOADED_RAW_DIR", tmp_path)
    start = Mock(return_value="queued")
    monkeypatch.setattr(admin, "start_conversion", start)
    with TestClient(app, follow_redirects=False) as client:
        assert client.post("/admin/upload").status_code == 422
        result = client.post("/admin/upload", files={"files": ("photo.jpg", b"image")})
        assert result.status_code == 303
        assert (tmp_path / "photo.jpg").read_bytes() == b"image"
        start.assert_called_once()
