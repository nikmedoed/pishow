import logging
from copy import copy

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from src.routes.devices import on_device_worker
from src.settings import MEDIA_PATH, device_queue_manager, templates
from src.utils.device import get_device_id, is_outdated_ios
from src.utils.gradient import get_random_svg_gradient
from src.utils.video_background import get_static_background_path


def _select_slide(request: Request):
    device_id = get_device_id(request, request.cookies.get("device_id"))
    device_info = device_queue_manager.get_device_info(device_id)
    try:
        result = device_queue_manager.get_next(device_id)
        if device_info.show_counters and result is not None:
            media, position, total = result
            counters_text = f"{position} / {total}"
        else:
            media = result
            counters_text = None
    except Exception as e:
        logging.error(f"Error retrieving media for device {device_id}: {e}")
        media = None
        counters_text = "No media for your setting"

    return device_id, copy(device_info), media, counters_text


async def get_media_page(request: Request):
    device_id, device_info, media, counters_text = await on_device_worker(_select_slide, request)
    if media is None:
        content = None
        refresh_time = device_info.photo_time * 2
        is_video = False
        background_file_url = get_random_svg_gradient()
        include_inline_video = False
        file_name = device_info.device_name
    else:
        refresh_time = media.duration + 3 if media.is_video else device_info.photo_time
        content = f"{MEDIA_PATH}/{media.relative_path}"
        background_file_url = content
        if media.is_video and not device_info.video_background:
            background_file_url = await run_in_threadpool(get_static_background_path, media.file)
        is_video = media.is_video
        include_inline_video = is_outdated_ios(request.headers.get("user-agent", ""))
        file_name = media.file

    modern = device_info.modern_mode and not is_outdated_ios(request.headers.get("user-agent", ""))
    if request.url.path == "/slide" or (modern and "legacy" not in request.query_params):
        slide = {
            "modern": modern, "music": device_info.mpd_music,
            "url": content, "seconds": refresh_time, "video": is_video,
            "background": str(background_file_url), "dynamic": device_info.video_background,
            "sound": device_info.video_sound, "counter": counters_text,
            "name": str(file_name) if device_info.show_names else None,
        }
        if request.url.path == "/slide":
            return JSONResponse(slide, headers={"Cache-Control": "no-store"})
        response = templates.TemplateResponse(request, "modern.jinja2", {"slide": slide})
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie("device_id", device_id, max_age=31536000, httponly=True)
        return response

    response = templates.TemplateResponse(
        request,
        "index.jinja2",
        {
            "file_url": content,
            "refresh_time": None if request.query_params.get("refresh") == "false" else refresh_time,
            "is_video": is_video,
            "dynamic_background": device_info.video_background,
            "video_sound": device_info.video_sound,
            "background_file_url": background_file_url,
            "include_inline_video": include_inline_video,
            "counters_text": counters_text,
            "file_name": file_name if device_info.show_names else None,
        },
    )
    response.set_cookie(key="device_id", value=device_id, max_age=31536000, path="/", httponly=True)
    return response


async def pause(request):
    return JSONResponse({"redirect_url": "/?refresh=false"})


async def next_file(request):
    return JSONResponse({"redirect_url": "/"})


routes = [
    Route("/", get_media_page),
    Route("/slide", get_media_page),
    Route("/pause", pause, methods=["POST"]),
    Route("/next", next_file, methods=["POST"]),
]
