from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Route, Router, WebSocketRoute

from src.device_manager import SETTINGS_LIST
from src.routes.devices import on_device_worker
from src.routes.music import start_music, tv_pcm
from src.routes.old import get_media_page
from src.routes.settings import save_settings
from src.settings import device_queue_manager as manager
from src.utils.device import is_tv_device


def preferences(device, form=None):
    if device not in manager.devices_info:
        return JSONResponse({}, 404)
    if form is not None:
        info = manager.get_device_info(device)
        before = (info.collections, info.only_photo, info.sequential_mode)
        save_settings(device, form, quick="collection" in form, restart="restart" in form)
        changed = before != (info.collections, info.only_photo, info.sequential_mode)
        return JSONResponse({"restart": changed or "collection" in form or "restart" in form})
    info = manager.get_device_info(device)
    folders, _ = manager.list_collections()
    return JSONResponse({
        "values": {key: getattr(info, key) for key in SETTINGS_LIST if key != "modern_mode"},
        "name_mode": info.name_mode if info.show_names else "none",
        "name": info.name,
        "seconds": info.photo_time,
        "dynamic": info.video_background,
        "selected": info.collections,
        "defaults": manager.default_collections,
        "folders": [{"id": item.id, "count": item.files_count} for item in folders],
    }, headers={"Cache-Control": "no-store"})


async def tv_request(request):
    # Packaged webOS apps have a file origin and cannot use device cookies.
    device = request.headers.get("x-pishow-tv", "")
    if not is_tv_device(device):
        return JSONResponse({}, 400)
    if request.url.path == "/tv/settings":
        if request.method == "POST":
            async with request.form() as form:
                return await on_device_worker(preferences, device, form)
        return await on_device_worker(preferences, device)
    if request.method == "POST":
        return await start_music(request, device)
    return await get_media_page(request, device)


app = CORSMiddleware(
    Router(routes=[
        WebSocketRoute("/pcm", tv_pcm),
        Route("/slide", tv_request),
        Route("/music", tv_request, methods=["POST"]),
        Route("/settings", tv_request, methods=["GET", "POST"]),
    ]),
    allow_origins=["null", "file://", "file://com.pishow.tv"],
    allow_methods=["GET", "POST"],
    allow_headers=["X-Pishow-TV", "X-Pishow"],
    max_age=3600,
)
