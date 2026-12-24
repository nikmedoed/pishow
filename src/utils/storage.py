import pickle
from contextlib import contextmanager
from pathlib import Path
from struct import Struct
from tempfile import NamedTemporaryFile


@contextmanager
def staged_file(destination: Path):
    """Publish a complete file on the same filesystem, including on Windows."""
    with NamedTemporaryFile(dir=destination.parent, prefix=".pishow-", suffix=".part", delete=False) as f:
        temporary = Path(f.name)
    try:
        yield temporary
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def save_pickle(destination: Path, data):
    with staged_file(destination) as temporary:
        with temporary.open("wb") as stream:
            pickle.dump(data, stream)


# The first pickle remains a list readable by older versions. Between rebuilds
# the only mutation is pop(), so the remaining length identifies the exact prefix.
_POSITION = Struct(">II")
_MASK = 0xFFFFFFFF
MIN_CHECKPOINT_SIZE = 256


def append_position(path, remaining):
    with path.open("r+b") as stream:
        stream.seek(0, 2)
        stream.write(_POSITION.pack(remaining, remaining ^ _MASK))


def load_queue_snapshot(path):
    with path.open("rb") as stream:
        keys = pickle.load(stream)
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            raise ValueError("Invalid queue snapshot")
        remaining = len(keys)
        while record := stream.read(_POSITION.size):
            # A torn tail is ignored. Force the next save to replace it.
            if len(record) != _POSITION.size:
                return keys[:remaining], False
            count, inverse = _POSITION.unpack(record)
            if count >= remaining or count ^ inverse != _MASK:
                return keys[:remaining], False
            remaining = count
        checkpointed = len(keys) >= MIN_CHECKPOINT_SIZE
        del keys[remaining:]
        return keys, checkpointed
