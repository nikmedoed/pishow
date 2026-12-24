import os
from pathlib import Path
from tempfile import TemporaryDirectory

# Configure before importing the app. Never touch the real disk or device queues.
_sandbox = TemporaryDirectory()
root = Path(_sandbox.name)
os.environ.update(
    MEDIA_DIR=str(root),
    PISHOW_STORAGE_DIR=str(root / ".state"),
    CONVERTER_STARTUP_DELAY_SECONDS="3600",
    SYNCTHING_AUTO_PAUSE="false",
)
(root / "sample photo.jpg").write_bytes(b"test-image")
