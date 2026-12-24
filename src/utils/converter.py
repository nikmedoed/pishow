import json
import logging
import os
import signal
import subprocess
import sys
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from threading import Event
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from PIL import Image, ImageOps

from src.settings import (
    CONVERT_LOCK_FILE,
    CONVERTER_FFMPEG_THREADS,
    SYNCTHING_API_KEY,
    SYNCTHING_API_URL,
    SYNCTHING_AUTO_PAUSE,
    SYNCTHING_FOLDER_ID,
    UPLOADED_DIR,
)
from src.utils.conversion_state import update_state
from src.utils.converter_names import _parse_datetime_from_name, get_new_filename
from src.utils.converter_queue import ConversionQueue, QueueItem
from src.utils.converter_video import _probe_video_duration, encode_video
from src.utils.files import get_capture_date, get_video_capture_date
from src.utils.storage import staged_file
from src.utils.syncthing import SyncthingPauseManager

try:  # pragma: no cover - optional dependency
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # pragma: no cover - optional dependency
    pass

logger = logging.getLogger("media converter")


def _debug_enabled() -> bool:
    value = os.getenv("DEBUG")
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _configure_logging() -> None:
    debug_enabled = _debug_enabled()
    logger.setLevel(logging.DEBUG if debug_enabled else logging.INFO)

    root_logger = logging.getLogger()
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
        logger.addHandler(handler)
        logger.propagate = False
    else:
        logger.propagate = True

    pillow_level = logging.INFO if debug_enabled else logging.WARNING
    for name in ("PIL", "PIL.TiffImagePlugin"):
        pillow_logger = logging.getLogger(name)
        pillow_logger.setLevel(pillow_level)
        pillow_logger.propagate = False


_configure_logging()

STOP_EVENT = Event()


def _handle_signal(signum, _frame) -> None:  # pragma: no cover - signal handler
    if not STOP_EVENT.is_set():
        logger.info("Received signal %s. Converter will stop soon.", signum)
    STOP_EVENT.set()


def _install_signal_handlers() -> None:  # pragma: no cover - signal handling
    for candidate in (getattr(signal, "SIGUSR1", None), signal.SIGTERM, getattr(signal, "SIGINT", None)):
        if candidate is None:
            continue
        try:
            signal.signal(candidate, _handle_signal)
        except (AttributeError, ValueError):
            continue


IMAGE_MAX_WIDTH = 3840
IMAGE_MAX_HEIGHT = 2160
IMAGE_QUALITY = 60


class StopRequested(Exception):
    """Raised when the worker should abort and exit."""


def _now() -> datetime:
    return datetime.now().astimezone()


def _output_path(name: str) -> Path:
    # Normalizing names can collapse distinct originals, e.g. photo (1) and photo (2).
    target = UPLOADED_DIR / name
    candidate = target
    index = 1
    while candidate.exists():
        candidate = target.with_name(f"{target.stem}-{index}{target.suffix}")
        index += 1
    return candidate


def _write_error_log(file_path: Path, error_text: str) -> None:
    file_path.with_name(file_path.name + ".pishow-error.txt").write_text(error_text, encoding="utf-8")


def _remove_converted_source(file_path: Path, original: os.stat_result):
    # A second upload or sync can replace the input while FFmpeg still reads it.
    current = file_path.stat()
    if (
        not os.path.samestat(original, current)
        or original.st_size != current.st_size
        or original.st_mtime_ns != current.st_mtime_ns
    ):
        logger.warning("Keeping changed input %s for the next batch", file_path)
        return
    file_path.unlink()

    error_path = file_path.with_name(file_path.name + ".pishow-error.txt")
    if error_path.exists():
        error_path.unlink()


class Converter:
    def __init__(self, server_port: str, queue=None):
        self.server_port = server_port
        self.queue = ConversionQueue() if queue is None else queue
        self.processed = 0
        self.errors: List[Dict[str, str]] = []
        self.current: Optional[QueueItem] = None
        self._last_state_payload: Optional[Dict[str, object]] = None
        self._ffmpeg_threads = CONVERTER_FFMPEG_THREADS
        if self._ffmpeg_threads:
            logger.info("Limiting ffmpeg to %s thread(s)", self._ffmpeg_threads)
        if SYNCTHING_AUTO_PAUSE and SYNCTHING_FOLDER_ID:
            self._syncthing_manager = SyncthingPauseManager(
                SYNCTHING_API_URL,
                SYNCTHING_FOLDER_ID,
                api_key=SYNCTHING_API_KEY,
            )
        else:
            if SYNCTHING_AUTO_PAUSE:
                logger.warning("Syncthing auto pause enabled but SYNCTHING_FOLDER_ID is missing")
            self._syncthing_manager = None

    @staticmethod
    def _check_stop(process: Optional[subprocess.Popen] = None) -> None:
        if not STOP_EVENT.is_set():
            return
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        raise StopRequested

    def _state_payload(self, status: str, current: Optional[Dict[str, object]]) -> Dict[str, object]:
        current_percent = 0.0
        if current and isinstance(current.get("percent"), (int, float)):
            current_percent = max(0.0, min(float(current["percent"]), 100.0))
        pending = len(self.queue)
        total = self.processed + pending + (1 if current else 0)
        if total:
            completed = self.processed + (current_percent / 100.0)
            percent = round((completed / total) * 100.0, 2)
        else:
            percent = 0.0
        return {
            "status": status,
            "total": total,
            "processed": self.processed,
            "remaining": pending,
            "percent": percent,
            "current": current,
            "errors": [dict(error) for error in self.errors],
        }

    def _publish_state(self, payload: Dict[str, object], *, force: bool = False) -> None:
        if not force and self._last_state_payload == payload:
            return
        self._last_state_payload = deepcopy(payload)
        update_state(payload)

    def _set_state(
        self,
        status: str,
        current: Optional[Dict[str, object]],
        *,
        force: bool = False,
    ) -> None:
        self._publish_state(self._state_payload(status, current), force=force)

    def _remember_error(self, item: QueueItem, message: str) -> None:
        entry = {
            "file": item.relative_path,
            "message": message,
            "timestamp": _now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self.errors.append(entry)
        self.errors[:] = self.errors[-10:]

    def _current_payload(
        self,
        item: QueueItem,
        *,
        percent: Optional[float] = None,
        eta: Optional[float] = None,
        duration: Optional[float] = None,
    ) -> Dict[str, object]:
        payload: Dict[str, object] = {
            "file": item.relative_path,
            "type": item.file_type,
            "index": self.processed + 1,
        }
        if percent is not None:
            payload["percent"] = round(max(0.0, min(percent, 100.0)), 2)
        if eta is not None:
            payload["eta_seconds"] = round(max(eta, 0.0), 1)
        if duration is not None:
            payload["duration_seconds"] = round(max(duration, 0.0), 1)
        return payload

    def _convert_image(self, item: QueueItem) -> None:
        path = item.absolute_path
        source = path.stat()
        self._check_stop()
        with Image.open(path) as img:
            capture = get_capture_date(img) or _parse_datetime_from_name(path.name) or _now()
            ImageOps.exif_transpose(img, in_place=True)
            width, height = img.size
            ratio = min(1.0, IMAGE_MAX_WIDTH / max(width, 1), IMAGE_MAX_HEIGHT / max(height, 1))
            if img.mode not in ("RGB", "L"):
                working = img.convert("RGB")
            else:
                working = img
            if ratio < 1.0:
                new_size = (max(1, int(width * ratio)), max(1, int(height * ratio)))
                working = working.resize(new_size, Image.LANCZOS)
            output_name = get_new_filename(path.name, capture, ext=".jpg")
            output_path = _output_path(output_name)
            self._check_stop()
            with staged_file(output_path) as temporary:
                working.save(temporary, "JPEG", quality=IMAGE_QUALITY, optimize=True)
                self._check_stop()
        _remove_converted_source(path, source)
        logger.info("Converted image %s -> %s", item.relative_path, output_path.name)

    def _convert_video(self, item: QueueItem) -> None:
        path = item.absolute_path
        source = path.stat()
        capture = get_video_capture_date(path)
        output_name = get_new_filename(path.name, capture, ext=".mp4")
        output_path = _output_path(output_name)
        duration = _probe_video_duration(path)
        if duration is not None and duration <= 0:
            duration = None
        current = self._current_payload(item, percent=0.0, eta=duration, duration=duration)
        self._set_state("running", current, force=True)

        def progress(seconds):
            if duration:
                payload = self._current_payload(
                    item, percent=seconds * 100 / duration, eta=duration - seconds, duration=duration
                )
                self._set_state("running", payload)

        with staged_file(output_path) as temporary:
            encode_video(path, temporary, self._ffmpeg_threads, self._check_stop, progress)
            self._check_stop()
        final_payload = self._current_payload(item, percent=100.0, eta=0.0, duration=duration)
        self._set_state("running", final_payload, force=True)
        _remove_converted_source(path, source)
        logger.info("Converted video %s -> %s", item.relative_path, output_path.name)

    def _process_item(self, item: QueueItem) -> None:
        if not item.absolute_path.exists():
            logger.warning("File %s missing, skipping", item.relative_path)
            return
        logger.info("Processing %s", item.relative_path)
        self.current = item
        current_payload = self._current_payload(item, percent=0.0)
        self._set_state("running", current_payload, force=True)
        try:
            if item.file_type == "video":
                self._convert_video(item)
            else:
                self._convert_image(item)
        finally:
            self.current = None

    def _notify_server(self) -> None:
        if not self.server_port:
            return
        try:
            url = f"http://localhost:{self.server_port}/admin/update_content"
            httpx.post(url, follow_redirects=False, timeout=5.0)
        except Exception as exc:
            logger.warning("Unable to notify server: %s", exc)

    def run(self) -> None:
        if not self.queue:
            self._set_state("idle", None, force=True)
            return
        context = (
            self._syncthing_manager.pause_during_conversion() if self._syncthing_manager else nullcontext()
        )
        with context:
            self._set_state("running", None, force=True)
            try:
                while not STOP_EVENT.is_set():
                    if not len(self.queue):
                        if not self.queue.refresh_from_disk():
                            break
                        continue
                    item = self.queue.pop_next()
                    if item is None:
                        continue
                    try:
                        self._process_item(item)
                    except StopRequested:
                        self.queue.push_front(item)
                        raise
                    except Exception as exc:
                        logger.exception("Error processing %s", item.relative_path)
                        self.queue.failed.add(item.relative_path)
                        try:
                            _write_error_log(item.absolute_path, str(exc))
                        except OSError:
                            logger.exception("Cannot save conversion error")
                        self._remember_error(item, str(exc))
                        self._set_state("running", None, force=True)
                    else:
                        self.processed += 1
                    finally:
                        self._set_state("running", None)
            except StopRequested:
                logger.info("Stop requested. Leaving remaining files in the queue.")
                self._set_state("restarting", None, force=True)
            finally:
                self._set_state("idle", None, force=True)
                logger.info("Conversion finished. Processed %s files", self.processed)
        if self.processed and not STOP_EVENT.is_set():
            self._notify_server()


def main() -> None:
    port = sys.argv[1] if len(sys.argv) > 1 else "8000"
    if CONVERT_LOCK_FILE.exists():
        logger.info("Converter already running.")
        return
    payload = {"pid": os.getpid(), "started": _now().isoformat()}
    try:
        with CONVERT_LOCK_FILE.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle)
    except FileExistsError:
        logger.info("Converter already running.")
        return
    except OSError as exc:
        logger.error("Unable to create lock file: %s", exc)
        return
    try:
        STOP_EVENT.clear()
        _install_signal_handlers()
        converter = Converter(port)
        converter.run()
    except Exception:
        logger.exception("Unexpected converter crash")
    finally:
        if CONVERT_LOCK_FILE.exists():
            CONVERT_LOCK_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
