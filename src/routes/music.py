import asyncio
import os
from contextlib import asynccontextmanager

from starlette.responses import JSONResponse
from starlette.routing import Route

from src.routes.devices import on_device_worker
from src.settings import device_queue_manager

_start_lock = asyncio.Lock()
_last_start = 0.0


async def ensure_playing(command):
    status = dict(await command("status"))
    if status.get("playlistlength") == "0":
        playlists = {value for key, value in await command("listplaylists") if key == "playlist"}
        source = next((p for p in ("for_all", "for_all.m3u") if p in playlists), None)
        if source:
            await command(f'load "{source}"')
        else:
            root = await command('lsinfo ""')
            await command('add "main"' if ("directory", "main") in root else 'add "/"')
        await command("shuffle")
    for flag in ("repeat 1", "single 0", "random 0", "consume 0", "crossfade 3"):
        await command(flag)
    if status.get("state") != "play":
        await command("play")


@asynccontextmanager
async def mpd_connection():
    reader, writer = await asyncio.open_connection(
        os.getenv("MPD_HOST", "127.0.0.1"), int(os.getenv("MPD_PORT", "6600"))
    )

    async def command(line):
        writer.write((line + "\n").encode())
        await writer.drain()
        rows = []
        while True:
            reply = await reader.readline()
            if reply == b"OK\n":
                return rows
            if not reply or reply.startswith(b"ACK"):
                raise OSError("MPD command failed")
            key, _, value = reply.decode().rstrip("\n").partition(": ")
            rows.append((key, value))

    try:
        if not (await reader.readline()).startswith(b"OK MPD "):
            raise OSError("Invalid MPD greeting")
        yield command
    finally:
        writer.close()


async def start_mpd():
    async with mpd_connection() as command:
        await ensure_playing(command)


async def has_listeners(port):
    process = await asyncio.create_subprocess_exec(
        "ss", "-Hnto", "state", "established", f"( sport = :{port} )",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 3)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise OSError("Failed to inspect MPD stream connections")
    # The persist timer means the receiver stopped accepting stream data.
    return any(b"timer:(persist," not in line for line in output.splitlines() if line.strip())


async def pause_if_idle(port):
    async with mpd_connection() as command:
        outputs = await command("outputs")
        plugins = [value for key, value in outputs if key == "plugin"]
        enabled = [value for key, value in outputs if key == "outputenabled"]
        if plugins != ["httpd"] or enabled != ["1"]:
            return
        status = dict(await command("status"))
        if status.get("state") == "play" and not await has_listeners(port):
            await command("pause 1")


async def watch_listeners():
    if os.getenv("MPD_HOST", "127.0.0.1") not in {"127.0.0.1", "::1", "localhost"}:
        return
    if os.getenv("MPD_STREAM_URL") and not os.getenv("MPD_STREAM_PORT"):
        return
    try:
        port = int(os.getenv("MPD_STREAM_PORT", "8000"))
    except ValueError:
        return
    if not 1 <= port <= 65535:
        return
    loop = asyncio.get_running_loop()
    idle_since = None
    while True:
        await asyncio.sleep(5)
        try:
            if await has_listeners(port):
                idle_since = None
                continue
            now = loop.time()
            if idle_since is None:
                idle_since = now
            async with _start_lock:
                if now - max(idle_since, _last_start) >= 60:
                    await asyncio.wait_for(pause_if_idle(port), 10)
        except (OSError, ValueError, asyncio.TimeoutError):
            idle_since = None


async def pause_mpd():
    async with mpd_connection() as command:
        await command("pause 1")


async def start_music(request, tv_id=None):
    global _last_start
    device = tv_id or request.cookies.get("device_id")
    if not device or request.headers.get("x-pishow") != "music":
        return JSONResponse({}, 403)
    if tv_id and tv_id not in device_queue_manager.devices_info:
        return JSONResponse({}, 403)
    info = await on_device_worker(device_queue_manager.get_device_info, device)
    if not ((tv_id or info.modern_mode) and info.mpd_music):
        return JSONResponse({}, 403)
    try:
        async with _start_lock:
            if tv_id and request.query_params.get("action") == "pause":
                await asyncio.wait_for(pause_mpd(), 10)
                return JSONResponse({"paused": True})
            if tv_id and request.query_params.get("action") == "keep":
                # A playing TV video temporarily owns the hardware player.
                _last_start = asyncio.get_running_loop().time()
                return JSONResponse({})
            await asyncio.wait_for(start_mpd(), 10)
            _last_start = asyncio.get_running_loop().time()
    except (OSError, ValueError, asyncio.TimeoutError):
        return JSONResponse({}, 503)
    return JSONResponse({"stream": os.getenv("MPD_STREAM_URL") or None})


routes = [Route("/music/start", start_music, methods=["POST"])]


async def tv_pcm(socket):
    from starlette.websockets import WebSocketDisconnect

    from src.utils.device import is_tv_device

    if socket.headers.get("origin") not in {"null", "file://", "file://com.pishow.tv"}:
        return await socket.close()
    await socket.accept()
    try:
        device = await asyncio.wait_for(socket.receive_text(), 5)
        if not is_tv_device(device) or device not in device_queue_manager.devices_info:
            return await socket.close(1008)
        info = await on_device_worker(device_queue_manager.get_device_info, device)
        if not info.mpd_music:
            return await socket.close(1008)

        url = os.getenv("MPD_STREAM_URL") or "http://127.0.0.1:8000/stream.mp3"
        if url.startswith("/"):
            url = "http://127.0.0.1:7777" + url
        process = await asyncio.create_subprocess_exec(
            "ffmpeg", "-nostdin", "-loglevel", "error", "-probesize", "8192",
            "-analyzeduration", "100000", "-i", url, "-vn", "-ac", "2", "-ar", "44100",
            "-f", "s16le", "pipe:1", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            while True:
                chunk = await asyncio.wait_for(process.stdout.readexactly(17640), 25)
                await asyncio.wait_for(socket.send_bytes(chunk), 5)
        finally:
            if process.returncode is None:
                process.kill()
            await process.communicate()
    except WebSocketDisconnect:
        return
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError):
        await socket.close(1011)
