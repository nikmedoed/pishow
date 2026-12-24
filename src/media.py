import hashlib
import logging
import mimetypes
import os
import pickle
import random
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from urllib.parse import quote

from src.utils.media_collections import (
    collection_id_from_relative_path,
    normalize_collection_id,
)
from src.utils.storage import save_pickle

logger = logging.getLogger(__name__)


@dataclass
class MediaFile:
    file: str
    relative_path: str
    collection_id: str = "/"
    is_video: bool = False
    duration: int = None


def get_video_duration(file_path: Path) -> int:
    """Return video duration in seconds."""
    try:
        from pymediainfo import MediaInfo

        media_info = MediaInfo.parse(file_path)
        for track in media_info.tracks:
            if track.track_type == "Video" and track.duration:
                return int(track.duration / 1000)
    except Exception as e:
        logger.error("Error fetching video duration for %s: %s", file_path, e)
    return 0


class MediaDict(dict):
    photo_keys = None
    video_keys = None

    def __init__(
        self,
        media_dir: Path,
        background_suffix: str = None,
        uploaded_media_raw: Path = None,
        metadata_cache_file: Path | None = None,
        *args,
        **kwargs,
    ):
        """
        Initialize the MediaDict.
        :param media_dir: Directory containing media files.
        """
        super().__init__(*args, **kwargs)
        self.media_dir = media_dir
        self.background_suffix = background_suffix
        self.uploaded_media_raw = uploaded_media_raw
        self.metadata_cache_file = metadata_cache_file
        self._metadata_cache = self._load_metadata_cache()
        self._metadata_cache_dirty = False
        self.collections_index = {}
        self.photo_keys = self.video_keys = ()
        self._scan_lock = Lock()
        self._metadata_lock = Lock()
        self.synced = False
        self.need_resync = False
        self._unavailable_logged = False
        self.sync_files()

    def _media_files(self, index):
        def fail(error):
            raise error

        for root, dirs, files in os.walk(self.media_dir, onerror=fail):
            parent = Path(root)
            rel = parent.relative_to(self.media_dir)
            index.setdefault(normalize_collection_id(rel.as_posix()) if rel.parts else "/", [])
            dirs[:] = [d for d in dirs if not d.startswith(".") and parent / d != self.uploaded_media_raw]
            for name in files:
                if name.startswith(".") or (self.background_suffix and name.endswith(self.background_suffix)):
                    continue
                yield parent / name

    def sync_files(self):
        with self._scan_lock:
            return self._scan()

    def _scan(self):
        """
        Synchronize media files from the directory.
        Returns a list of new keys.
        """
        new_keys = []
        found_keys = set()
        collections_index = {}
        additions = {}
        with self._metadata_lock:
            stale_metadata = set(self._metadata_cache)

        try:
            if not self.media_dir.is_dir():
                raise FileNotFoundError(self.media_dir)
            for file in self._media_files(collections_index):
                mime_type, _ = mimetypes.guess_type(file)
                if not (mime_type and (mime_type.startswith("image/") or mime_type.startswith("video/"))):
                    continue

                rel_path = str(file.relative_to(self.media_dir)).replace("\\", "/")
                stale_metadata.discard(rel_path)
                key = hashlib.md5(rel_path.encode("utf-8")).hexdigest()
                collection_id = collection_id_from_relative_path(rel_path)

                found_keys.add(key)
                if key not in self:
                    url = quote(rel_path)
                    additions[key] = MediaFile(
                        relative_path=url,
                        file=rel_path,
                        collection_id=collection_id,
                        is_video=mime_type.startswith("video/"),
                    )
                    new_keys.append(key)
                collections_index.setdefault(collection_id, []).append(key)
        except OSError as exc:
            self.synced = False
            self.need_resync = True
            if not self._unavailable_logged:
                logger.warning("Media directory %s is not available yet: %s", self.media_dir, exc)
                self._unavailable_logged = True
            return []

        self.update(additions)
        for key in list(self.keys()):
            if key not in found_keys:
                del self[key]

        # Drop stale metadata cache entries for removed files.
        with self._metadata_lock:
            for rel_path in stale_metadata:
                self._metadata_cache.pop(rel_path, None)
                self._metadata_cache_dirty = True
            self._save_metadata_cache()

        self.collections_index = {cid: tuple(keys) for cid, keys in collections_index.items()}
        self.photo_keys = tuple(key for key, media in self.items() if not media.is_video)
        self.video_keys = tuple(key for key, media in self.items() if media.is_video)
        self.synced = True
        self.need_resync = False
        if self._unavailable_logged:
            logger.info("Media directory %s is available", self.media_dir)
            self._unavailable_logged = False
        logger.debug(f"New files {len(new_keys)} total {len(self)}")
        return new_keys

    def __getitem__(self, key):
        item = super().get(key)
        if item is None or not item.relative_path:
            return None
        if not hasattr(item, "collection_id"):
            item.collection_id = collection_id_from_relative_path(item.file)
        file_path = self.media_dir / item.file
        if not file_path.exists():
            return None
        return item

    def ensure_duration(self, media: MediaFile) -> MediaFile:
        """Fill video duration if missing, using cache to avoid repeated heavy reads."""
        if media is None or not media.is_video:
            return media
        file_path = self.media_dir / media.file
        with self._metadata_lock:
            stat = file_path.stat()
            entry = self._metadata_cache.get(media.file)
            if (
                entry
                and entry.get("size") == stat.st_size
                and abs(entry.get("mtime", 0) - stat.st_mtime) < 0.001
                and entry.get("duration") is not None
            ):
                media.duration = entry["duration"]
            else:
                media.duration = get_video_duration(file_path)
                self._metadata_cache[media.file] = {
                    "duration": media.duration,
                    "size": stat.st_size,
                    "mtime": stat.st_mtime,
                }
                self._metadata_cache_dirty = True
                self._save_metadata_cache()
        return media

    def get_random_photo_background(self):
        keys = self.photo_keys
        if keys:
            for _ in range(5):
                item = self[random.choice(keys)]
                if item:
                    return item.file

    def count_for_collections(self, collection_ids):
        if not collection_ids:
            return len(self)
        index = self.collections_index
        return sum(len(index.get(cid, ())) for cid in set(map(normalize_collection_id, collection_ids)))

    def keys_for_collections(self, collection_ids):
        if (not self.synced) or self.need_resync:
            self.sync_files()
        if not collection_ids:
            return list(self.keys())
        index = self.collections_index
        ids = dict.fromkeys(map(normalize_collection_id, collection_ids))
        return [key for cid in ids for key in index.get(cid, ())]

    def mark_dirty(self):
        """Mark indexes stale so the next queue build will resync."""
        self.need_resync = True

    def ensure_metadata(self, key: str):
        """
        Ensure media exists and has minimal metadata.
        Returns MediaFile or None if missing.
        """
        media = self.get(key)
        if media is None:
            return None
        try:
            if media.is_video:
                return self.ensure_duration(media)
            if (self.media_dir / media.file).is_file():
                return media
        except OSError:
            pass
        return None

    def _load_metadata_cache(self):
        if self.metadata_cache_file and self.metadata_cache_file.exists():
            try:
                with self.metadata_cache_file.open("rb") as f:
                    data = pickle.load(f)
                    return data if isinstance(data, dict) else {}
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Failed to load metadata cache: %s", exc)
        return {}

    def _save_metadata_cache(self):
        if not self.metadata_cache_file or not self._metadata_cache_dirty:
            return
        try:
            save_pickle(self.metadata_cache_file, self._metadata_cache)
            self._metadata_cache_dirty = False
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to save metadata cache: %s", exc)
