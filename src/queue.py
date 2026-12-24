import logging
import random
from pathlib import Path
from threading import Thread

from src.media import MediaDict
from src.utils.storage import MIN_CHECKPOINT_SIZE, append_position, load_queue_snapshot, save_pickle

logger = logging.getLogger(__name__)


class DeviceQueue:
    def __init__(
        self,
        device_id: str,
        media_dict: MediaDict,
        storage_dir: Path,
        shuffle: bool = True,
        active_keys_getter=None,
        active_count_getter=None,
    ):
        """
        Initialize the device queue.
        :param device_id: Device identifier.
        :param media_dict: Global media dictionary.
        :param storage_dir: Directory to store the queue file.
        :param shuffle: Whether to shuffle the queue.
        """
        self.device_id = device_id
        self.media_dict = media_dict
        self.storage_file = storage_dir / f"queue_{device_id}.pkl"
        self.shuffle = shuffle
        self.active_keys_getter = active_keys_getter
        self.active_count_getter = active_count_getter
        self.queue = []
        self._prefetch_thread: Thread | None = None
        self._prefetch_only_photo = False
        self.static_background = True
        self.load_queue()
        self._saved_empty = not self.queue
        # Only update the queue if it is empty.
        if not self.queue:
            self.update_queue(replace=True, persist=False)

    def load_queue(self):
        """Load queue from file or initialize empty queue."""
        self._checkpointed = False
        try:
            self.queue, self._checkpointed = load_queue_snapshot(self.storage_file)
        except FileNotFoundError:
            self.queue = []
        except Exception as exc:
            logger.error("Could not load queue for %s: %s", self.device_id, exc)
            self.queue = []

    def save_queue(self, *, popped=False):
        """Write a new snapshot after any reorder, and small offsets after pops."""
        try:
            if popped and self._checkpointed and self.queue:
                try:
                    append_position(self.storage_file, len(self.queue))
                    return
                except OSError:
                    self._checkpointed = False
            save_pickle(self.storage_file, self.queue)
            self._checkpointed = len(self.queue) >= MIN_CHECKPOINT_SIZE
            self._saved_empty = not self.queue
        except Exception as exc:
            logger.error("Could not save queue for %s: %s", self.device_id, exc)

    def delete_dump(self):
        """Delete queue file (if exists) and clear in-memory queue."""
        try:
            if self.storage_file.exists():
                self.storage_file.unlink()
                logger.debug(f"Queue file {self.storage_file} deleted for device {self.device_id}.")
        except Exception as e:
            logger.error(f"Error deleting queue file for device {self.device_id}: {e}")
        self.queue = []

    def update_queue(self, keys: list = None, replace: bool = False, *, persist: bool = True):
        """
        Update the queue with new keys.
        If keys is None, use keys from the active_keys_getter or media_dict.
        When replace=True the queue is rebuilt from scratch.
        """
        self._checkpointed = False
        keys = self._get_keys(keys)
        if not keys:
            if self.queue:
                self.queue = []
                self.save_queue()
            logger.warning("Queue update resulted in empty queue for %s", self.device_id)
            return

        if replace:
            combined = keys
        else:
            incoming = set(keys)
            keys.reverse()
            combined = keys + [key for key in self.queue if key not in incoming]

        if self.shuffle:
            random.shuffle(combined)
        self.queue = combined
        if persist:
            self.save_queue()
        logger.debug(f"Queue updated for device {self.device_id}: {len(self.queue)} items.")

    def get_next_counters(self, only_photo=False):
        media = self.get_next(only_photo=only_photo)
        total = self.active_count_getter() if self.active_count_getter else len(self._get_keys(None))
        if media is None or total == 0:
            return None
        position = total - len(self.queue)
        return media, position, total

    def get_next(self, only_photo=False):
        """
        Retrieve the next valid media file from the queue.
        If the queue is empty after update, return None.
        """
        if not self.media_dict.media_dir.is_dir():
            return None  # Preserve playback position while the volume is offline.
        self._prefetch_only_photo = only_photo
        # Try the remainder and at most one fresh cycle. A collection may
        # contain only videos, or the disk may have disappeared mid-show.
        changed = False
        for _ in range(2 if self.queue else 1):
            if not self.queue:
                self.update_queue(replace=True, persist=False)
            while self.queue:
                key = self.queue.pop()
                changed = True
                item = self.media_dict.get(key)
                if item is None or (only_photo and item.is_video):
                    continue
                media = self.media_dict.ensure_metadata(key)
                if media is not None:
                    # A persisted empty list already represents the next cycle.
                    if self.queue or not self._saved_empty:
                        self.save_queue(popped=True)
                    self._prefetch_next(only_photo)
                    return media
        if changed and not self._saved_empty:
            self.save_queue()
        return None

    def _get_keys(self, keys):
        if keys is not None:
            return list(dict.fromkeys(keys))
        if self.active_keys_getter is not None:
            try:
                return list(dict.fromkeys(self.active_keys_getter()))
            except Exception as exc:  # pragma: no cover - defensive
                logger.error("Failed to fetch active keys for %s: %s", self.device_id, exc)
                return []
        return list(self.media_dict)

    def _ensure_video_background(self, media):
        """Warm up static background for videos if missing."""
        try:
            from src.utils.video_background import get_static_background_path
        except Exception as exc:  # pragma: no cover - defensive import
            logger.debug("Video background helper unavailable: %s", exc)
            return
        try:
            get_static_background_path(media.file)
        except Exception as exc:  # pragma: no cover - best effort
            logger.debug("Background warm-up failed for %s: %s", media.file, exc)

    def _prefetch_next(self, only_photo: bool | None = None):
        """Warm only the next few slides. Never mutate playback state from a worker."""
        if only_photo is not None:
            self._prefetch_only_photo = only_photo
        if not self.queue or (self._prefetch_thread and self._prefetch_thread.is_alive()):
            return

        upcoming = self.queue[-3:]
        photos_only = self._prefetch_only_photo

        def worker():
            for key in reversed(upcoming):
                item = self.media_dict.get(key)
                if item is None or not item.is_video or photos_only:
                    continue
                media = self.media_dict.ensure_metadata(key)
                if media is not None and self.static_background:
                    self._ensure_video_background(media)

        if not photos_only and any((item := self.media_dict.get(k)) and item.is_video for k in upcoming):
            self._prefetch_thread = Thread(target=worker, daemon=True)
            self._prefetch_thread.start()
