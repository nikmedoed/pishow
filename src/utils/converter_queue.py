import logging
import os
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from src.settings import UPLOADED_RAW_DIR
from src.utils.converter_types import ALL_EXTENSIONS, VIDEO_EXTENSIONS

VIDEO_SUFFIXES = {ext.lower() for ext in VIDEO_EXTENSIONS}

logger = logging.getLogger("media converter")


@dataclass
class QueueItem:
    relative_path: str
    file_type: str

    @property
    def absolute_path(self) -> Path:
        return UPLOADED_RAW_DIR / self.relative_path


def _raw_files():
    for root, folders, names in os.walk(UPLOADED_RAW_DIR):
        parent = Path(root)
        folders[:] = [
            name
            for name in folders
            if not name.startswith(".") and not (parent == UPLOADED_RAW_DIR and name == "failed")
        ]
        for name in names:
            path = parent / name
            if not name.startswith(".") and path.suffix.lower() in ALL_EXTENSIONS and path.is_file():
                yield path


class ConversionQueue:
    def __init__(self) -> None:
        self.items: deque[QueueItem] = deque()
        self.failed: set[str] = set()
        self.refresh_from_disk()

    def __len__(self) -> int:
        return len(self.items)

    def _existing_items(self) -> List[QueueItem]:
        existing: List[QueueItem] = []
        for item in self.items:
            if item.absolute_path.exists():
                existing.append(item)
        return existing

    def refresh_from_disk(self) -> int:
        """Reload queue items by scanning the raw upload directory."""
        preserved = self._existing_items()
        known_paths = {item.relative_path for item in preserved}
        new_items: List[QueueItem] = []
        try:
            if not UPLOADED_RAW_DIR.is_dir():
                raise FileNotFoundError(UPLOADED_RAW_DIR)
            for file_path in _raw_files():
                relative_path = file_path.relative_to(UPLOADED_RAW_DIR)
                suffix = file_path.suffix.lower()
                relative = relative_path.as_posix()
                if relative in known_paths or relative in self.failed:
                    continue
                file_type = "video" if suffix in VIDEO_SUFFIXES else "image"
                new_items.append(QueueItem(relative_path=relative, file_type=file_type))
        except OSError as exc:
            logger.warning("Raw upload directory %s is not available yet: %s", UPLOADED_RAW_DIR, exc)
            self.items = deque(preserved)
            return 0
        new_items.sort(key=lambda item: item.relative_path)
        if new_items:
            logger.debug("Queued %s new files", len(new_items))
        self.items = deque(preserved)
        self.items.extend(new_items)
        return len(new_items)

    def pop_next(self) -> Optional[QueueItem]:
        if not self.items:
            return None
        return self.items.popleft()

    def push_back(self, item: QueueItem) -> None:
        if item.absolute_path.exists():
            self.items.append(item)

    def push_front(self, item: QueueItem) -> None:
        if item.absolute_path.exists():
            self.items.appendleft(item)
