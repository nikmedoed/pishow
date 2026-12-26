import shutil
import subprocess

import pytest
from starlette.testclient import TestClient

from main import app
from src.settings import MEDIA_DIR


@pytest.mark.skipif(not all(map(shutil.which, ["ffmpeg", "ffprobe"])), reason="needs FFmpeg")
def test_tv_muted_ranges(tmp_path):
    source = MEDIA_DIR / "tracks.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x64:d=1",
            "-f",
            "lavfi",
            "-i",
            "anullsrc",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "1:a",
            "-shortest",
            "-c:v",
            "mpeg4",
            "-movflags",
            "+faststart",
            str(source),
        ],
        check=True,
        timeout=15,
    )
    try:
        client = TestClient(app)
        url = "/tv-muted/tracks.mp4"
        original = source.read_bytes()
        muted = client.get(url).content
        assert len(muted) == len(original)
        changes = [i for i, (a, b) in enumerate(zip(original, muted)) if a != b]
        assert len(changes) == 6  # trak -> free preserves the second byte
        for i in changes:
            response = client.get(url, headers={"Range": f"bytes={i}-{i + 1}"})
            assert response.status_code == 206
            assert response.content == muted[i : i + 2]
        assert client.get("/media/tracks.mp4").content == original
        result = tmp_path / "silent.mp4"
        result.write_bytes(muted)
        assert (
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type",
                    "-of",
                    "csv=p=0",
                    str(result),
                ]
            ).strip()
            == b"video"
        )
    finally:
        source.unlink()
