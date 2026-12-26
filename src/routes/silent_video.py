"""Serve ordinary PiShow MP4s with audio tracks marked as unused boxes."""

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse


def audio_offsets(path):
    # Seek over mdat. Keep box sizes and sample offsets intact even for Range requests.
    offsets = []
    budget = 4096
    video = False

    with open(path, "rb") as source:

        def boxes(start, end):
            nonlocal budget
            while start < end:
                budget -= 1
                source.seek(start)
                header = source.read(8)
                size = int.from_bytes(header[:4], "big") or end - start
                if size == 1:
                    size = int.from_bytes(source.read(8), "big")
                payload = source.tell()
                if budget < 0 or len(header) != 8 or not payload <= start + size <= end:
                    raise ValueError
                yield header[4:], start + 4, payload, start + size
                start += size

        for kind, _, start, end in boxes(0, source.seek(0, 2)):
            if kind == b"moof":
                raise ValueError
            if kind != b"moov":
                continue
            for track, offset, a, b in boxes(start, end):
                if track != b"trak":
                    continue
                for media, _, c, d in boxes(a, b):
                    if media != b"mdia":
                        continue
                    for field, _, e, f in boxes(c, d):
                        if field == b"hdlr" and f - e >= 12:
                            source.seek(e + 8)
                            handler = source.read(4)
                            if handler == b"vide":
                                video = True
                            elif handler == b"soun":
                                offsets.append(offset)
    if not video:
        raise ValueError
    return offsets


class SilentVideo(FileResponse):
    async def __call__(self, scope, receive, send):
        try:
            offsets = await run_in_threadpool(audio_offsets, self.path)
        except (ValueError, OSError):
            raise HTTPException(415) from None

        # Only single ranges have a contiguous file offset.
        if "," in Headers(scope=scope).get("range", ""):
            raise HTTPException(416)
        position = 0

        async def patched(message):
            nonlocal position
            if message["type"] == "http.response.start" and message["status"] == 206:
                position = int(Headers(raw=message["headers"])["content-range"].split()[1].split("-")[0])
            if message["type"] == "http.response.body" and self.status_code in (200, 206):
                body = message.get("body", b"")
                end = position + len(body)
                for offset in offsets:
                    left, right = max(position, offset), min(end, offset + 4)
                    if left < right:
                        body = (
                            body[: left - position]
                            + b"free"[left - offset : right - offset]
                            + body[right - position :]
                        )
                message["body"] = body
                position = end
            await send(message)

        await super().__call__({**scope, "extensions": {}}, receive, patched)
