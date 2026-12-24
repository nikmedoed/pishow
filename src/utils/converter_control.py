import json
import logging
import os
import signal
import time
from datetime import datetime
from importlib import import_module
from threading import Event, Lock, Thread
from types import ModuleType
from typing import TYPE_CHECKING, Optional

from src.settings import (
    CONVERT_LOCK_FILE,
    CONVERTER_THROTTLE_SECONDS,
)
from src.utils.conversion_state import get_state, update_state
from src.utils.converter_queue import ConversionQueue

logger = logging.getLogger("media converter")

_PROCESS_LOCK = Lock()
_RESTART = Event()
_CONVERTER_THREAD: Optional[Thread] = None
_CONVERTER_MODULE: Optional[ModuleType] = None

if TYPE_CHECKING:  # pragma: no cover - typing helpers
    from src.utils.converter import Converter as ConverterType


def _thread_is_running() -> bool:
    thread = _CONVERTER_THREAD
    return thread is not None and thread.is_alive()


def _load_converter_module() -> ModuleType:
    global _CONVERTER_MODULE
    if _CONVERTER_MODULE is None:
        _CONVERTER_MODULE = import_module("src.utils.converter")
    return _CONVERTER_MODULE


def _read_lock_payload() -> Optional[dict]:
    if not CONVERT_LOCK_FILE.exists():
        return None
    try:
        with CONVERT_LOCK_FILE.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(pid, 0) can terminate the target process on Windows.
        import _winapi

        try:
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
        except PermissionError:
            return True
        except OSError as exc:
            if exc.winerror == 87:
                return False
            raise
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    else:
        return True


def _clean_stale_lock() -> None:
    if CONVERT_LOCK_FILE.exists():
        logger.warning("Removing stale converter lock file.")
        CONVERT_LOCK_FILE.unlink(missing_ok=True)
    state = get_state()
    state.update({"status": "idle", "current": None})
    update_state(state)


def _active_pid() -> Optional[int]:
    payload = _read_lock_payload()
    if not payload:
        if CONVERT_LOCK_FILE.exists() and time.time() - CONVERT_LOCK_FILE.stat().st_mtime > 30:
            _clean_stale_lock()
        return None
    pid = payload.get("pid")
    if isinstance(pid, int) and _pid_is_running(pid):
        return pid
    _clean_stale_lock()
    return None


def _write_lock_file() -> bool:
    payload = {
        "pid": os.getpid(),
        "started": datetime.now().astimezone().isoformat(),
    }
    try:
        with CONVERT_LOCK_FILE.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle)
        return True
    except OSError as exc:
        logger.warning("Unable to claim converter lock: %s", exc)
        return False


def _remove_lock_file() -> None:
    try:
        CONVERT_LOCK_FILE.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Unable to remove converter lock file: %s", exc)


def is_conversion_running() -> bool:
    with _PROCESS_LOCK:
        return _thread_is_running() or _active_pid() is not None


def start_conversion(port: Optional[str] = None) -> str:
    with _PROCESS_LOCK:
        if _thread_is_running():
            return "Conversion already running."
        if _active_pid() is not None:
            return "Conversion already running."

        queue = ConversionQueue()
        pending = len(queue.items)
        if pending == 0:
            update_state(
                {
                    "status": "idle",
                    "total": 0,
                    "processed": 0,
                    "remaining": 0,
                    "percent": 0.0,
                    "current": None,
                }
            )
            return "Nothing to convert"

        converter_module = _load_converter_module()
        converter: ConverterType = converter_module.Converter(port or "8000", queue=queue)

        def _run_converter() -> None:
            try:
                worker = converter
                while True:
                    worker.run()
                    with _PROCESS_LOCK:
                        if not _RESTART.is_set():
                            break
                        _RESTART.clear()
                        converter_module.STOP_EVENT.clear()
                    worker = converter_module.Converter(port or "8000")
            finally:
                _remove_lock_file()
                with _PROCESS_LOCK:
                    global _CONVERTER_THREAD
                    _CONVERTER_THREAD = None

        thread = Thread(target=_run_converter, daemon=True)
        if not _write_lock_file():
            return "Could not acquire conversion lock."
        _RESTART.clear()
        converter_module.STOP_EVENT.clear()
        state = get_state()
        state.update(
            {
                "status": "scheduled",
                "total": pending,
                "processed": 0,
                "remaining": pending,
                "percent": 0.0,
                "current": None,
            }
        )
        update_state(state)
        try:
            thread.start()
        except RuntimeError:
            _remove_lock_file()
            update_state({"status": "idle"})
            raise
        global _CONVERTER_THREAD
        _CONVERTER_THREAD = thread

    return f"Conversion started for {pending} files."


def stop_local_conversion():
    """Let the in-process worker close FFmpeg and restore Syncthing on shutdown."""
    with _PROCESS_LOCK:
        thread = _CONVERTER_THREAD
        if thread is None:
            return
        _RESTART.clear()
        _load_converter_module().STOP_EVENT.set()
    thread.join(timeout=30)
    if thread.is_alive():
        logger.warning("Converter still stopping after 30 seconds")


def request_restart() -> bool:
    with _PROCESS_LOCK:
        if _thread_is_running():
            state = get_state()
            state["status"] = "restarting"
            update_state(state)
            _RESTART.set()
            _load_converter_module().STOP_EVENT.set()
            return True

    signal_to_send = getattr(signal, "SIGUSR1", None) or signal.SIGTERM
    pid = _active_pid()
    if pid is None:
        return False
    if pid == os.getpid():
        logger.warning("Converter lock references the web process; clearing stale lock.")
        _clean_stale_lock()
        return False
    try:
        os.kill(pid, signal_to_send)
    except ProcessLookupError:
        _clean_stale_lock()
        return False
    except PermissionError:
        logger.warning("Insufficient permissions to signal converter process %s", pid)
        return False
    state = get_state()
    state["status"] = "restarting"
    update_state(state)
    time.sleep(0.1)
    return True


def _initialize_lock_state() -> None:
    try:
        _active_pid()
    except Exception as exc:  # pragma: no cover - defensive logging only
        logger.debug("Converter lock validation failed: %s", exc)


_initialize_lock_state()


def get_conversion_status() -> dict:
    state = get_state()
    throttle = max(CONVERTER_THROTTLE_SECONDS, 0)
    state.setdefault("throttle_seconds", throttle)
    last_update = state.get("last_update")

    def _normalize(ts: Optional[str]) -> Optional[str]:
        if not ts or not isinstance(ts, str):
            return ts
        candidate = ts
        if candidate.endswith("Z"):
            candidate = candidate[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            return ts
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M:%S")

    normalized_last = _normalize(last_update)
    if normalized_last:
        state["last_update"] = normalized_last

    errors = state.get("errors") or []
    for error in errors:
        if isinstance(error, dict):
            ts = error.get("timestamp")
            normalized = _normalize(ts)
            if normalized:
                error["timestamp"] = normalized
    return state
