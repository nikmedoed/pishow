import pickle
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from main import app
from src.device_manager import DeviceQueueManager
from src.media import MediaDict, MediaFile
from src.utils.storage import save_pickle


def test_scan_failure_is_not_published(tmp_path, monkeypatch):
    (tmp_path / "old.jpg").touch()
    media = MediaDict(tmp_path)
    before = dict(media)

    def interrupted(index):
        yield tmp_path / "new.jpg"
        raise OSError("offline")

    monkeypatch.setattr(media, "_media_files", interrupted)
    assert media.sync_files() == []
    assert media == before and not media.synced


def test_counters_and_collections_use_index(tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    for i in range(5):
        (tmp_path / f"{i}.jpg").touch()
    media = MediaDict(tmp_path)
    manager = DeviceQueueManager(media, tmp_path)
    manager.update_device_info("tv", show_counters=True)
    queue, _ = manager["tv"]
    monkeypatch.setattr(queue, "_get_keys", Mock(side_effect=AssertionError("queue rebuilt")))
    monkeypatch.setattr("os.walk", Mock(side_effect=AssertionError("rescan")))
    assert manager.get_next("tv")[1:] == (1, 5)
    assert manager.get_next("tv")[1:] == (2, 5)
    assert manager.list_collections()[1] == {"/": "/", "empty": "empty"}


def test_disconnect_keeps_position_and_pickle(tmp_path):
    root = tmp_path / "disk"
    root.mkdir()
    for name in ["one.jpg", "two.jpg"]:
        (root / name).touch()
    manager = DeviceQueueManager(MediaDict(root), tmp_path)
    first = manager.get_next("tv")
    offline = tmp_path / "offline"
    root.rename(offline)
    assert manager.get_next("tv") is None
    offline.rename(root)
    restarted = DeviceQueueManager(MediaDict(root), tmp_path)
    assert restarted.get_next("tv").file != first.file


def test_metadata_replacement(tmp_path, monkeypatch):
    clip = tmp_path / "clip.mp4"
    clip.touch()
    probe = Mock(side_effect=[10, 20])
    monkeypatch.setattr("src.media.get_video_duration", probe)
    media = MediaDict(tmp_path, metadata_cache_file=tmp_path / "metadata.pkl")
    (key,) = media.video_keys
    assert media.ensure_metadata(key).duration == 10
    assert media.ensure_metadata(key).duration == 10
    clip.write_bytes(b"updated")
    assert media.ensure_metadata(key).duration == 20
    assert probe.call_count == 2


def test_interrupted_save(tmp_path):
    path = tmp_path / "queue.pkl"
    save_pickle(path, ["photo"])
    with pytest.raises((AttributeError, pickle.PicklingError)):
        save_pickle(path, [lambda: None])
    assert pickle.loads(path.read_bytes()) == ["photo"]
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("agent,inline", [("iPhone; CPU iPhone OS 9_3", True), ("iPad; CPU OS 10_0", False)])
def test_sound_and_device_isolation(agent, inline, monkeypatch):
    from src.routes import old

    video = MediaFile("clip.mp4", "clip.mp4", is_video=True, duration=21)
    monkeypatch.setattr(old.device_queue_manager, "get_next", lambda _: video)
    monkeypatch.setattr(old, "get_static_background_path", lambda _: "/poster.jpg")
    with TestClient(app, headers={"user-agent": agent}) as client:
        client.cookies.set("device_id", "loud")
        client.post("/go", data={"video_sound": "on"}, follow_redirects=False)
        html = client.get("/").text
        assert ("enableInlineVideo(video" in html) == inline
        assert "video.volume = 1.0" in html and 'content="24"' in html
        client.cookies.clear()
        client.cookies.set("device_id", "silent")
        html = client.get("/").text
        assert "controls muted" in html and "video.volume" not in html


def test_parallel_slides_and_health(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from src.routes import old

    entered = Event()
    resume = Event()

    def wait_for_disk(device_id):
        entered.set()
        assert resume.wait(5)
        return MediaFile("test.jpg", "test.jpg")

    monkeypatch.setattr(old.device_queue_manager, "get_next", wait_for_disk)
    with TestClient(app, headers={"user-agent": "test-blocked"}) as client, ThreadPoolExecutor(2) as pool:
        pending = pool.submit(client.get, "/")
        try:
            assert entered.wait(2)
            assert pool.submit(client.get, "/health").result(timeout=2).status_code == 200
        finally:
            resume.set()
        assert "test.jpg" in pending.result().text


def test_single_photo_does_not_rewrite_queue(tmp_path, monkeypatch):
    (tmp_path / "photo.jpg").touch()
    manager = DeviceQueueManager(MediaDict(tmp_path), tmp_path)
    save = Mock()
    monkeypatch.setattr("src.queue.save_pickle", save)
    for _ in range(5):
        assert manager.get_next("tv").file == "photo.jpg"
    save.assert_not_called()


def test_import_does_not_repeat_previous_slides(tmp_path):
    for name in ["a.jpg", "b.jpg"]:
        (tmp_path / name).touch()
    media = MediaDict(tmp_path)
    manager = DeviceQueueManager(media, tmp_path)
    first = manager.get_next("tv").file
    (tmp_path / "c.jpg").touch()
    manager.add_new_media(media.sync_files())
    assert {manager.get_next("tv").file for _ in range(2)} == {"a.jpg", "b.jpg", "c.jpg"} - {first}


def test_long_queue_old_pickle_and_torn_tail(tmp_path):
    from src.queue import DeviceQueue

    (tmp_path / "a.jpg").touch()
    media = MediaDict(tmp_path)
    (key,) = media.photo_keys
    path = tmp_path / "queue_tv.pkl"
    original = [key] * 1000
    save_pickle(path, original)
    size = path.stat().st_size
    queue = DeviceQueue("tv", media, tmp_path)
    for _ in range(3):
        assert queue.get_next().file == "a.jpg"
    assert path.stat().st_size == size + 3 * 8
    with path.open("rb") as stream:
        assert pickle.load(stream) == original
    with path.open("ab") as stream:
        stream.write(b"cut")
    resumed = DeviceQueue("tv", media, tmp_path)
    assert len(resumed.queue) == 997
    resumed.get_next()
    assert len(DeviceQueue("tv", media, tmp_path).queue) == 996
    resumed.update_queue([key], replace=True)
    assert DeviceQueue("tv", media, tmp_path).queue == [key]
