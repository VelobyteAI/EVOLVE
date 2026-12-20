import asyncio
import contextvars

from ..observation import probes


def traced(function, args):
    device = getattr(getattr(function, "__self__", None), "device", None)
    listeners = probes.intercept(device)
    try:
        return function(*args)
    finally:
        probes.finish(listeners)


async def complete(function, *args):
    context = contextvars.copy_context()
    if probes.observers:
        function, args = traced, (function, args)
    pending = asyncio.get_running_loop().run_in_executor(None, context.run, function, *args)
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        while not pending.done():
            try:
                await asyncio.shield(pending)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not pending.cancelled():
            pending.exception()
        raise
