import logging
import os
from abc import ABC, abstractmethod
from pathlib import Path
from threading import Event, Thread

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

from src.settings import (
    MEDIA_DIR,
    MEDIA_POLL_INTERVAL_SECONDS,
    MEDIA_RETRY_INTERVAL_SECONDS,
    UPLOADED_RAW_DIR,
    VIDEO_BACKGROUND_SUFFIX,
    ensure_media_directories,
    media_handler,
)

logger = logging.getLogger("Watchdog")


class MediaFolderHandler(FileSystemEventHandler):
    """Signal the worker without scanning the library in watchdog callbacks."""

    def __init__(self, pending: Event):
        self.pending = pending
        self.root = MEDIA_DIR.absolute()
        self.raw = UPLOADED_RAW_DIR.absolute()

    def _visible(self, path):
        if not path or path.endswith(VIDEO_BACKGROUND_SUFFIX):
            return False
        absolute = Path(path).absolute()
        if not absolute.is_relative_to(self.root) or absolute.is_relative_to(self.raw):
            return False
        return not any(part.startswith(".") for part in absolute.relative_to(self.root).parts)

    def on_any_event(self, event):
        if event.event_type in {"created", "deleted", "moved"} and (
            self._visible(event.src_path) or self._visible(event.dest_path)
        ):
            self.pending.set()


class DirectoryWatch(ABC):
    """Own one observer and reconnect when its directory or emitter is replaced."""

    def __init__(self, directory, handler, *, startup_delay=0):
        self.directory = directory
        self.handler = handler
        self.startup_delay = startup_delay
        self.stopped = Event()
        self._thread = Thread(target=self._run, daemon=True)

    @abstractmethod
    def connected(self):
        """Reconcile files that arrived while disconnected."""

    @abstractmethod
    def poll(self, interval):
        """Handle pending events. Return False to reconnect."""

    def _run(self):
        if self.stopped.wait(self.startup_delay):
            return
        while not self.stopped.is_set():
            if ensure_media_directories():
                try:
                    self._observe()
                except OSError as exc:
                    logger.warning("Waiting for %s: %s", self.directory, exc)
            self.stopped.wait(MEDIA_RETRY_INTERVAL_SECONDS)

    def _observe(self):
        original = self.directory.stat()
        # Host-side changes on Docker Desktop bind mounts may not emit events.
        observer = (
            PollingObserver(timeout=MEDIA_POLL_INTERVAL_SECONDS)
            if MEDIA_POLL_INTERVAL_SECONDS
            else Observer()
        )
        try:
            observer.schedule(self.handler, str(self.directory), recursive=True)
            observer.start()
            if not self.stopped.is_set():
                self.connected()
            while not self.stopped.is_set():
                if not self.poll(MEDIA_RETRY_INTERVAL_SECONDS):
                    break
                if not observer.is_alive() or not all(e.is_alive() for e in observer.emitters):
                    break
                if not os.path.samestat(original, self.directory.stat()):
                    break
        finally:
            observer.stop()
            if observer.ident is not None:
                observer.join()

    def start(self):
        self._thread.start()

    def stop(self):
        self.stopped.set()

    def join(self):
        self._thread.join(timeout=MEDIA_RETRY_INTERVAL_SECONDS + 1)


class MediaObserver(DirectoryWatch):
    def __init__(self):
        self._pending = Event()
        super().__init__(MEDIA_DIR, MediaFolderHandler(self._pending))

    def connected(self):
        media_handler.sync_files()

    def poll(self, interval):
        if self._pending.wait(interval):
            # Bound batching latency even during continuous imports.
            if self.stopped.wait(0.5):
                return False
            self._pending.clear()
            media_handler.sync_files()
        return media_handler.synced and ensure_media_directories()

    def stop(self):
        super().stop()
        self._pending.set()
