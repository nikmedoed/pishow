import asyncio
import logging
import os
import secrets
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from src.routes import admin, music, old, settings, tv
from src.routes.silent_video import SilentVideo
from src.settings import MEDIA_DIR, MEDIA_PATH
from src.utils.converter_control import stop_local_conversion
from src.utils.converter_watchdog import ConversionWatchdog
from src.utils.watchdg import MediaObserver

logging.basicConfig(
    level=logging.DEBUG if os.getenv("DEBUG", "").lower() in {"1", "true", "yes", "on"} else logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)


class OptionalDirectoryStaticFiles(StaticFiles):
    async def check_config(self) -> None:
        try:
            await super().check_config()
        except (RuntimeError, OSError):
            # MEDIA_DIR may live on a removable/network disk. Missing media should
            # be a temporary 404, not an application-level crash.
            return

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except OSError:
            raise HTTPException(status_code=404)


@asynccontextmanager
async def lifespan(app: Starlette):
    media_observer = MediaObserver()
    conversion_watchdog = ConversionWatchdog()
    media_observer.start()
    listener_watchdog = asyncio.create_task(music.watch_listeners())
    try:
        conversion_watchdog.start()
        yield
    finally:
        listener_watchdog.cancel()
        with suppress(asyncio.CancelledError):
            await listener_watchdog
        media_observer.stop()
        conversion_watchdog.stop()
        await run_in_threadpool(media_observer.join)
        await run_in_threadpool(conversion_watchdog.join)
        await run_in_threadpool(stop_local_conversion)


async def health(request):
    return JSONResponse({"status": "ok"})


class SilentFiles(OptionalDirectoryStaticFiles):
    def file_response(self, full_path, stat_result, scope, status_code=200):
        return SilentVideo(full_path, stat_result=stat_result, media_type="video/mp4",
                           headers={"Cache-Control": "no-store"})


app = Starlette(
    lifespan=lifespan,
    routes=[
        Route("/health", health),
        Mount("/tv", tv.app),
        Mount("/tv-muted", SilentFiles(directory=str(MEDIA_DIR), check_dir=False)),
        Mount(
            MEDIA_PATH, OptionalDirectoryStaticFiles(directory=str(MEDIA_DIR), check_dir=False), name="media"
        ),
        Mount("/static", StaticFiles(directory=Path(__file__).parent / "src/static"), name="static"),
        *old.routes,
        *music.routes,
        *settings.routes,
        *admin.routes,
    ],
)
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SESSION_SECRET") or secrets.token_urlsafe(32))
