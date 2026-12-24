import shutil
from pathlib import PureWindowsPath

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from src.device_manager import SETTINGS_LIST
from src.routes.devices import on_device_worker
from src.routes.settings import required, save_settings, settings_page
from src.settings import UPLOADED_DIR, UPLOADED_RAW_DIR, device_queue_manager, templates
from src.utils.converter_control import (
    get_conversion_status,
    is_conversion_running,
    request_restart,
    start_conversion,
)
from src.utils.device import valid_device_id
from src.utils.files import count_files_recursive
from src.utils.storage import staged_file

SETTINGS_CHECKS = {**SETTINGS_LIST, "video_background": "Video Background"}


def _validated_id(value):
    if not valid_device_id(value):
        raise HTTPException(400, "Invalid device ID")
    return value


async def admin_dashboard(request: Request):
    counts = await run_in_threadpool(_upload_counts)
    return await on_device_worker(_render_dashboard, request, counts)


def _upload_counts():
    return count_files_recursive(UPLOADED_RAW_DIR), count_files_recursive(UPLOADED_DIR)


def _render_dashboard(request, counts):
    devices = device_queue_manager.devices_info
    md = device_queue_manager.media_dict
    media_total = len(md)
    media_photos = len(md.photo_keys) if md.photo_keys else 0
    media_videos = len(md.video_keys) if md.video_keys else 0
    collections, collection_labels = device_queue_manager.list_collections()

    update_msg = request.session.pop("update_msg", None)
    conversion_state = get_conversion_status()
    response = templates.TemplateResponse(
        request,
        "admin.jinja2",
        {
            "devices": devices,
            "media_total": media_total,
            "media_photos": media_photos,
            "media_videos": media_videos,
            "update_msg": update_msg,
            "device_queue_manager": device_queue_manager,
            "settings_checks": SETTINGS_CHECKS,
            "upload_raw": counts[0],
            "uploaded": counts[1],
            "conversion_state": conversion_state,
            "conversion_active": is_conversion_running()
            or conversion_state.get("status") in {"running", "scheduled", "restarting"},
            "collections": collections,
            "collection_labels": collection_labels,
            "default_collections": device_queue_manager.default_collections,
        },
    )
    return response


async def update_default_collections(request: Request):
    async with request.form() as form:
        selected = form.getlist("collections")
    await on_device_worker(device_queue_manager.set_default_collections, selected)
    request.session["update_msg"] = "Default collections updated."
    return RedirectResponse(url="/admin", status_code=303)


async def update_content(request: Request):
    new_keys = await run_in_threadpool(device_queue_manager.media_dict.sync_files)
    if new_keys:
        await on_device_worker(device_queue_manager.add_new_media, new_keys)
        update_status = f"New media added: {len(new_keys)}"
    else:
        update_status = "No new media found."
    request.session["update_msg"] = update_status
    return RedirectResponse(url="/admin", status_code=303)


async def clear_queue(request: Request):
    async with request.form() as form:
        device_id = _validated_id(required(form, "device_id"))
    await on_device_worker(device_queue_manager.delete_queue, device_id)
    return RedirectResponse(url="/admin", status_code=303)


async def delete_device(request: Request):
    async with request.form() as form:
        device_id = _validated_id(required(form, "device_id"))
    await on_device_worker(device_queue_manager.delete_device, device_id)
    return RedirectResponse(url="/admin", status_code=303)


async def admin_device_settings(request):
    device_id = _validated_id(request.path_params["device_id"])
    if request.method == "POST":
        async with request.form() as form:
            await on_device_worker(save_settings, device_id, form)
        return RedirectResponse("/admin", 303)
    return await on_device_worker(settings_page, request, device_id, admin=True)


async def reset_device_collections(request: Request):
    device_id = _validated_id(request.path_params["device_id"])
    await on_device_worker(device_queue_manager.update_device_info, device_id, collections=None)
    request.session["update_msg"] = "Collections reset to default."
    return RedirectResponse(url="/admin", status_code=303)


async def quick_start_device_collection(request: Request):
    device_id = _validated_id(request.path_params["device_id"])
    async with request.form() as form:
        collection = required(form, "collection")
    await on_device_worker(device_queue_manager.update_device_info, device_id, collections=[collection], force_reset_queue=True)
    request.session["update_msg"] = "Quick start collection saved."
    return RedirectResponse(url="/admin", status_code=303)


async def upload_files(request):
    async with request.form() as form:
        files = form.getlist("files")
        if not files or not all(isinstance(f, UploadFile) for f in files):
            raise HTTPException(422, "Expected uploaded files")
        return await run_in_threadpool(_store_uploads, request, files)


def _store_uploads(request, files):
    for file in files:
        name = file.filename
        if (
            not name
            or name in (".", "..")
            or PureWindowsPath(name).name != name
            or ":" in name
            or "\x00" in name
        ):
            raise HTTPException(400, "Invalid filename")
        if (UPLOADED_RAW_DIR / name).is_symlink():
            raise HTTPException(400, "Invalid destination")
    try:
        for file in files:
            destination = UPLOADED_RAW_DIR / file.filename
            with staged_file(destination) as temporary, temporary.open("wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
        port = str(request.url.port or "8000")
        conversion_message = start_conversion(port)
        message = f"Files uploaded. {conversion_message}"
    except Exception as e:
        message = f"Uploading error: {e}"
    request.session["update_msg"] = message
    return RedirectResponse(url="/admin", status_code=303)


async def convert_existing_files(request: Request):
    port = str(request.url.port or "8000")
    request.session["update_msg"] = await run_in_threadpool(start_conversion, port)
    return RedirectResponse(url="/admin", status_code=303)


async def restart_conversion(request: Request):
    if await run_in_threadpool(request_restart):
        message = "Conversion restart requested."
    else:
        message = "Converter is not active."
    request.session["update_msg"] = message
    return RedirectResponse(url="/admin", status_code=303)


async def conversion_status(request) -> JSONResponse:
    return JSONResponse(get_conversion_status())


routes = [
    Route("/admin", admin_dashboard, methods=["GET"]),
    Route("/admin/defaults/collections", update_default_collections, methods=["POST"]),
    Route("/admin/update_content", update_content, methods=["POST"]),
    Route("/admin/clear_queue", clear_queue, methods=["POST"]),
    Route("/admin/delete_device", delete_device, methods=["POST"]),
    Route("/admin/{device_id}/collections/reset", reset_device_collections, methods=["POST"]),
    Route("/admin/{device_id}/collections/quick", quick_start_device_collection, methods=["POST"]),
    Route("/admin/upload", upload_files, methods=["POST"]),
    Route("/admin/convert", convert_existing_files, methods=["POST"]),
    Route("/admin/conversion/restart", restart_conversion, methods=["POST"]),
    Route("/admin/conversion/status", conversion_status, methods=["GET"]),
    Route("/admin/{device_id}", admin_device_settings, methods=["GET", "HEAD", "POST"]),
]
