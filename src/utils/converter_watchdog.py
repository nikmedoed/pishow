from pathlib import Path
from threading import Event
from time import monotonic

from watchdog.events import FileSystemEventHandler

from src.settings import CONVERTER_STARTUP_DELAY_SECONDS, CONVERTER_THROTTLE_SECONDS, UPLOADED_RAW_DIR
from src.utils.converter_control import is_conversion_running, start_conversion
from src.utils.converter_types import ALL_EXTENSIONS
from src.utils.watchdg import DirectoryWatch


class _ConversionHandler(FileSystemEventHandler):
    def __init__(self):
        self.pending = Event()

    def on_any_event(self, event):
        if event.is_directory or event.event_type not in {"created", "moved"}:
            return
        path = Path(event.dest_path if event.event_type == "moved" else event.src_path)
        if path.suffix.lower() in ALL_EXTENSIONS and not path.name.startswith("."):
            self.pending.set()


class ConversionWatchdog(DirectoryWatch):
    def __init__(
        self,
        throttle_seconds: int = CONVERTER_THROTTLE_SECONDS,
        startup_delay_seconds: int = CONVERTER_STARTUP_DELAY_SECONDS,
    ):
        super().__init__(UPLOADED_RAW_DIR, _ConversionHandler(), startup_delay=max(0, startup_delay_seconds))
        self.throttle = max(0, throttle_seconds)
        self.deadline = None

    def connected(self):
        self.deadline = monotonic()

    def poll(self, interval):
        if self.deadline is not None:
            interval = min(interval, max(0, self.deadline - monotonic()))
        if self.handler.pending.wait(interval):
            self.handler.pending.clear()
            self.deadline = monotonic() + self.throttle
        if self.stopped.is_set():
            return False
        if self.deadline is not None and monotonic() >= self.deadline:
            if is_conversion_running():
                self.deadline = monotonic() + max(self.throttle, 1)
            else:
                start_conversion()
                self.deadline = None
        return True

    def stop(self):
        super().stop()
        self.handler.pending.set()
