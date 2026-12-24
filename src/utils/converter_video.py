import logging
import subprocess
from collections import deque
from pathlib import Path
from threading import Thread
from typing import List, Optional

from pymediainfo import MediaInfo

from src.settings import (
    CONVERTER_HIGH_RES_PRESET,
    CONVERTER_MAX_VIDEO_HEIGHT,
    CONVERTER_MAX_VIDEO_LONG_EDGE,
    CONVERTER_MAX_VIDEO_SHORT_EDGE,
    CONVERTER_MAX_VIDEO_WIDTH,
    CONVERTER_VIDEO_PRESET,
)

logger = logging.getLogger("media converter")


def _probe_video_duration(input_path: Path) -> Optional[float]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(input_path),
    ]
    try:
        result = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30, check=True
        )
    except Exception as exc:  # pragma: no cover - depends on ffprobe availability
        logger.warning("Unable to read duration for %s: %s", input_path.name, exc)
        return None
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def _probe_video_dimensions(input_path: Path) -> Optional[tuple[int, int]]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=s=,:p=0",
        str(input_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=True,
        )
    except Exception as exc:  # pragma: no cover - depends on ffprobe availability
        logger.warning("Unable to read dimensions for %s: %s", input_path.name, exc)
    else:
        line = result.stdout.strip()
        if line:
            parts = line.split(",")
            if len(parts) == 2:
                try:
                    width = int(parts[0])
                    height = int(parts[1])
                except ValueError:
                    pass
                else:
                    if width > 0 and height > 0:
                        return width, height

    # Fall back to pymediainfo if ffprobe is unavailable or returned invalid data.
    try:
        media_info = MediaInfo.parse(input_path)
    except Exception as exc:  # pragma: no cover - optional dependency failures
        logger.warning("Unable to read dimensions via MediaInfo for %s: %s", input_path.name, exc)
        return None

    for track in media_info.tracks:
        if track.track_type != "Video":
            continue
        width = getattr(track, "width", None)
        height = getattr(track, "height", None)
        if width in (None, 0) or height in (None, 0):
            continue
        try:
            width_int = int(width)
            height_int = int(height)
        except (TypeError, ValueError):
            continue
        rotation = getattr(track, "rotation", None)
        try:
            rotation_int = int(rotation) if rotation is not None else 0
        except (TypeError, ValueError):
            rotation_int = 0
        if rotation_int % 180 != 0:
            width_int, height_int = height_int, width_int
        if width_int > 0 and height_int > 0:
            return width_int, height_int
    return None


def _scaled_dimensions(width: int, height: int) -> Optional[tuple[int, int]]:
    constraints: List[float] = []
    max_width = max(CONVERTER_MAX_VIDEO_WIDTH, 0)
    max_height = max(CONVERTER_MAX_VIDEO_HEIGHT, 0)
    max_long_edge = max(CONVERTER_MAX_VIDEO_LONG_EDGE, 0)
    max_short_edge = max(CONVERTER_MAX_VIDEO_SHORT_EDGE, 0)
    long_edge = max(width, height)
    short_edge = min(width, height)

    if max_width:
        constraints.append(width / max_width)
    if max_height:
        constraints.append(height / max_height)
    if max_long_edge:
        constraints.append(long_edge / max_long_edge)
    if max_short_edge:
        constraints.append(short_edge / max_short_edge)

    if not constraints:
        return None

    scale_factor = max(constraints)
    if scale_factor <= 1.0:
        return None
    new_width = max(2, int(width / scale_factor))
    new_height = max(2, int(height / scale_factor))
    # x264 requires even dimensions
    new_width -= new_width % 2
    new_height -= new_height % 2
    if new_width < 2 or new_height < 2:
        return None
    return new_width, new_height


def encode_video(path: Path, output_path: Path, threads, check_stop, progress):
    dimensions = _probe_video_dimensions(path)
    scaled = _scaled_dimensions(*dimensions) if dimensions else None
    scale_args = []
    preset = CONVERTER_VIDEO_PRESET
    if scaled:
        scale_args = ["-vf", f"scale={scaled[0]}:{scaled[1]}"]
        preset = CONVERTER_HIGH_RES_PRESET or preset
        logger.info("Scaling %s from %s to %s", path.name, dimensions, scaled)
    thread_args = ["-threads", str(threads)] if threads else []
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-y",
        *thread_args,
        "-i",
        str(path),
        "-c:v",
        "libx264",
        *thread_args,
        "-preset",
        preset,
        "-crf",
        "30",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "faststart",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-map_metadata",
        "-1",
        "-progress",
        "pipe:1",
        "-nostats",
        "-loglevel",
        "error",
        *scale_args,
        "-f",
        "mp4",
        str(output_path),
    ]
    # Drain both streams together so a corrupt video cannot fill a second pipe.
    errors = deque(maxlen=20)
    with subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace"
    ) as process:

        def read_progress():
            for line in process.stdout:
                if line.startswith("out_time_ms="):
                    try:
                        seconds = int(line.split("=", 1)[1]) / 1_000_000
                    except ValueError:
                        continue
                    progress(seconds)
                elif "=" not in line:
                    errors.append(line[:500])

        reader = Thread(target=read_progress, daemon=True)
        reader.start()
        try:
            while True:
                check_stop(process)
                try:
                    code = process.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
            reader.join()
    if code or not output_path.stat().st_size:
        raise RuntimeError(f"ffmpeg failed (exit {code}): {''.join(errors)}")
