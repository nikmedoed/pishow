from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from src.device_manager import SETTINGS_LIST
from src.routes.devices import on_device_worker
from src.settings import device_queue_manager, templates
from src.utils.device import get_device_id, is_tv_device


def required(form, key):
    value = form.get(key)
    if not isinstance(value, str) or not value:
        raise HTTPException(422, f"Missing {key}")
    return value


def save_settings(device_id, form, *, quick=False, restart=False):
    try:
        seconds = max(5, int(form.get("photo_time") or 15))
    except (TypeError, ValueError):
        raise HTTPException(422, "Invalid photo_time") from None
    flags = {
        key: str(form.get(key, "")).lower() in {"on", "true", "1", "yes"}
        for key in SETTINGS_LIST
    }
    flags["modern_mode"] = is_tv_device(device_id) or flags["modern_mode"]
    flags["mpd_music"] = flags["modern_mode"] and flags["mpd_music"]
    mode = form.get("name_mode")
    if mode is None:
        mode = "full" if flags["show_names"] else "none"
    if mode not in {"none", "full", "short"}:
        raise HTTPException(422, "Invalid name mode")
    if "caption_style" in form:
        mode = form["caption_style"]
        if mode not in {"full", "short"}:
            raise HTTPException(422, "Invalid caption style")
    else:
        flags["show_names"] = mode != "none"
    collections = [required(form, "collection")] if quick else form.getlist("collections")
    device_queue_manager.update_device_info(
        device_id,
        photo_time=seconds,
        video_background=form.get("video_background") == "video",
        name=form.get("name", ""),
        name_mode=mode,
        collections=collections or None,
        force_reset_queue=quick or restart,
        **flags,
    )


def settings_page(request, device_id, *, admin=False):
    info = device_queue_manager.get_device_info(device_id)
    collections, labels = device_queue_manager.list_collections()
    action = f"/admin/{device_id}" if admin else "/go"
    return templates.TemplateResponse(
        request,
        "settings.jinja2",
        {
            "settings": vars(info),
            "device_id": device_id,
            "tv": is_tv_device(device_id),
            "form_action": action,
            "settings_checks": SETTINGS_LIST,
            "collections": collections,
            "collection_labels": labels,
            "selected_collections": info.collections or device_queue_manager.default_collections,
            "default_collections": device_queue_manager.default_collections,
            "uses_default_collections": info.collections is None,
            "show_default_controls": info.collections is not None,
            "reset_action": action + ("/collections/reset" if admin else "/reset"),
            "quick_start_action": action + ("/collections/quick" if admin else "/quick_start"),
        },
    )


async def device_settings(request: Request):
    device_id = await on_device_worker(get_device_id, request, request.cookies.get("device_id"))
    if request.method == "POST":
        async with request.form() as form:
            await on_device_worker(save_settings, device_id, form, quick=request.url.path.endswith("/quick_start"))
        return RedirectResponse("/", 303)
    return await on_device_worker(settings_page, request, device_id)


async def reset_device_collections(request):
    device_id = await on_device_worker(get_device_id, request, request.cookies.get("device_id"))
    await on_device_worker(device_queue_manager.update_device_info, device_id, collections=None)
    return RedirectResponse("/go", 303)


routes = [
    Route("/go", device_settings, methods=["GET", "HEAD", "POST"]),
    Route("/go/reset", reset_device_collections, methods=["POST"]),
    Route("/go/quick_start", device_settings, methods=["POST"]),
]
