import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial

# Serialize device mutations and snapshots as on the original event loop.
# Disk reads, pickle writes and MediaInfo must leave HTTP streaming responsive.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="devices")


async def on_device_worker(function, *args, **kwargs):
    return await asyncio.get_running_loop().run_in_executor(_worker, partial(function, *args, **kwargs))
