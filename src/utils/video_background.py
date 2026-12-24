import logging
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import quote

from src.settings import MEDIA_DIR, MEDIA_PATH, VIDEO_BACKGROUND_SUFFIX, media_handler
from src.utils.gradient import get_random_svg_gradient

_frame_lock = Lock()


def get_static_background_path(file_path: str) -> str:
    background = Path(file_path).with_suffix(VIDEO_BACKGROUND_SUFFIX)
    destination = MEDIA_DIR / background
    url = f"{MEDIA_PATH}/{quote(background.as_posix())}"
    if destination.is_file():
        return url

    # One decoder at a time across devices and background prefetch workers.
    with _frame_lock:
        if destination.is_file():
            return url
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            try:
                with TemporaryDirectory(dir=destination.parent, prefix=".frame-") as work:
                    temporary = Path(work) / "frame.background.jpg"
                    subprocess.run(
                        [
                            ffmpeg,
                            "-nostdin",
                            "-loglevel",
                            "error",
                            "-y",
                            "-i",
                            str(MEDIA_DIR / file_path),
                            "-ss",
                            "1",
                            "-frames:v",
                            "1",
                            str(temporary),
                        ],
                        check=True,
                        timeout=30,
                    )
                    if temporary.stat().st_size:
                        temporary.replace(destination)
                        return url
            except (OSError, subprocess.SubprocessError) as exc:
                logging.warning("Could not extract frame for %s: %s", file_path, exc)

    media = media_handler.get_random_photo_background()
    return f"{MEDIA_PATH}/{quote(media)}" if media else get_random_svg_gradient()
