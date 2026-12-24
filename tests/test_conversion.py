import json
import shutil
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import Mock

import pytest
from PIL import Image

from src.utils import converter, converter_queue
from src.utils.syncthing import SyncthingPauseManager


@pytest.fixture
def folders(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    output = tmp_path / "output"
    raw.mkdir()
    output.mkdir()
    monkeypatch.setattr(converter_queue, "UPLOADED_RAW_DIR", raw)
    monkeypatch.setattr(converter, "UPLOADED_DIR", output)
    return raw, output


def test_failed_file_does_not_loop(folders, monkeypatch):
    raw, output = folders
    bad = raw / "bad.jpg"
    bad.write_bytes(b"broken")
    (raw / "bad.txt").write_bytes(b"notes")
    for name in ["20200101-photo (1).png", "20200101-photo (2).png"]:
        Image.new("RGB", (16, 16)).save(raw / name)
    (raw / ".hidden.jpg").touch()
    worker = converter.Converter("")
    refresh = Mock(wraps=worker.queue.refresh_from_disk)
    monkeypatch.setattr(worker.queue, "refresh_from_disk", refresh)
    worker.run()
    assert refresh.call_count == 1
    assert worker.processed == 2
    assert len(worker.errors) == 1
    assert bad.read_bytes() == b"broken"
    assert (raw / "bad.txt").read_bytes() == b"notes"
    assert len(list(output.glob("*.jpg"))) == 2
    for file in output.iterdir():
        with Image.open(file) as image:
            image.verify()
    assert len(converter_queue.ConversionQueue()) == 1


def test_failed_encode_preserves_original_and_existing_result(folders, monkeypatch):
    raw, output = folders
    source = raw / "20200101-test.mov"
    source.write_bytes(b"original")
    existing = output / "20200101-000000-test.mp4"
    existing.write_bytes(b"existing")

    def fail(path, temporary, *args):
        temporary.write_bytes(b"incomplete")
        assert list(output.glob("*.mp4")) == [existing]
        raise RuntimeError("encoder interrupted")

    monkeypatch.setattr(converter, "encode_video", fail)
    monkeypatch.setattr(converter, "get_video_capture_date", lambda _: None)
    monkeypatch.setattr(converter, "_probe_video_duration", lambda _: 10)
    worker = converter.Converter("")
    worker.run()
    assert worker.errors[0]["message"] == "encoder interrupted"
    assert source.read_bytes() == b"original"
    assert list(output.iterdir()) == [existing]
    assert existing.read_bytes() == b"existing"


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs ffmpeg")
def test_real_video(folders):
    raw, output = folders
    source = raw / "test.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=64x48:duration=1",
            "-c:v",
            "libx264",
            str(source),
        ],
        check=True,
        timeout=20,
    )
    worker = converter.Converter("")
    worker.run()
    assert worker.processed == 1, worker.errors
    assert not source.exists()
    (result,) = output.iterdir()
    assert result.suffix == ".mp4" and converter._probe_video_duration(result) == pytest.approx(1)


@pytest.mark.parametrize(
    "paused,status,expected", [(True, {}, []), (True, {"paused": True}, []), (False, {}, [True, False])]
)
def test_syncthing_pause_ownership(paused, status, expected, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    config = {"paused": paused, "label": "test"}
    writes = []
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(status if self.path.startswith("/rest/db/") else config).encode())

        def do_PUT(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            writes.append((self.path, data, self.headers["X-API-Key"]))
            config.update(data)
            self.send_response(200)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            manager = SyncthingPauseManager(f"http://127.0.0.1:{server.server_port}", "demo", api_key="dummy")
            with pytest.raises(RuntimeError):
                with manager.pause_during_conversion():
                    assert config["paused"]
                    raise RuntimeError("test interruption")
        finally:
            server.shutdown()
            thread.join()
    assert requests[0] == "/rest/db/status?folder=demo"
    assert writes == [
        ("/rest/config/folders/demo", {"paused": flag, "label": "test"}, "dummy") for flag in expected
    ]
    assert config["paused"] == paused


def test_replaced_input_is_preserved(folders):
    raw, output = folders
    path = raw / "photo.png"
    path.write_bytes(b"first")
    original = path.stat()
    path.write_bytes(b"second")
    converter._remove_converted_source(path, original)
    assert path.read_bytes() == b"second"


def test_disk_reconnection(tmp_path, monkeypatch):
    from threading import Event

    from src.utils import converter_watchdog, watchdg

    raw = tmp_path / "raw"
    raw.mkdir()
    connected = Event()
    monkeypatch.setattr(watchdg, "MEDIA_RETRY_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(watchdg, "ensure_media_directories", raw.is_dir)
    monkeypatch.setattr(converter_watchdog, "UPLOADED_RAW_DIR", raw)
    monkeypatch.setattr(converter_watchdog, "is_conversion_running", lambda: False)
    monkeypatch.setattr(converter_watchdog, "start_conversion", connected.set)
    watch = converter_watchdog.ConversionWatchdog(0, 0)
    watch.start()
    try:
        assert connected.wait(3)
        connected.clear()
        raw.rename(tmp_path / "removed")
        raw.mkdir()
        assert connected.wait(3)
        connected.clear()
        (raw / "new.jpg").touch()
        assert connected.wait(3)
    finally:
        watch.stop()
        watch.join()
    assert not watch._thread.is_alive()


def test_exclusive_lock(tmp_path, monkeypatch):
    from src.utils import converter_control

    path = tmp_path / "converter.lock"
    monkeypatch.setattr(converter_control, "CONVERT_LOCK_FILE", path)
    path.write_text("another owner")
    assert not converter_control._write_lock_file()
    assert path.read_text() == "another owner"


def test_local_restart_and_stop(folders, monkeypatch):
    from threading import Event

    from src.utils import converter_control as control

    raw, output = folders
    (raw / "test.jpg").touch()
    monkeypatch.setattr(control, "CONVERT_LOCK_FILE", output / "test.lock")
    monkeypatch.setattr(converter, "STOP_EVENT", Event())
    started, restarted = Event(), Event()

    def run(worker):
        (restarted if started.is_set() else started).set()
        converter.STOP_EVENT.wait(5)

    monkeypatch.setattr(converter.Converter, "run", run)
    try:
        assert "started" in control.start_conversion()
        assert started.wait(2)
        assert control.request_restart()
        assert restarted.wait(2)
    finally:
        control.stop_local_conversion()
    assert not control.is_conversion_running()
    assert not control.CONVERT_LOCK_FILE.exists()
