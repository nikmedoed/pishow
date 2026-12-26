import re
import uuid

from starlette.requests import Request

from src.settings import device_queue_manager


def is_tv_device(value):
    return bool(re.fullmatch(r"lg-[0-9a-f]{32}", value))


def valid_device_id(value):
    return bool(value and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value))


def get_device_id(request: Request, cookie_device_id: str) -> str:
    user_agent = request.headers.get("user-agent", "unknown")
    client_ip = getattr(request.client, "host", "unknown")

    device_id = cookie_device_id
    if not valid_device_id(device_id):
        device_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, user_agent + client_ip))
    device_queue_manager.update_device_info(
        device_id,
        user_agent=user_agent,
        ip_address=client_ip,
    )
    return device_id


def is_outdated_ios(user_agent: str) -> bool:
    if "iPad" in user_agent or "iPhone" in user_agent:
        match = re.search(r'OS (\d+)_', user_agent)
        if match:
            ios_version = int(match.group(1))
            return ios_version < 10
    return False
