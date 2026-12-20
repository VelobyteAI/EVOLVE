import asyncio
import contextvars


async def complete(function, *args):
    context = contextvars.copy_context()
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
