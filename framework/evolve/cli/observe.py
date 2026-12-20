import asyncio
import logging
from contextlib import asynccontextmanager

from ..observation.reports import deployment, hardware
from ..observation.windows import Outcomes, Windows
from ..participation.outbox import batch, session
from ..runtime.group import leaves
from ..runtime.installation import execution_id
from .program import selection


def describe(args, catalog, fleet, providers, controller):
    program = None
    if not args.workers:
        _, space, choice = selection(args)
        program = space, getattr(args, "selected_program", None) or choice.describe()
    devices = [p.device for provider in providers for p in leaves(provider)]
    hardware_info = hardware(devices, local=not args.workers)
    execution = execution_id(providers, controller=controller, private=fleet.private)
    return {
        key: deployment(catalog, slot, execution, fleet.contract.id, hardware_info, program)
        for key, slot in (
            fleet.control.authorized if fleet.control else {fleet.current.id: fleet.current}
        ).items()
    }


async def record(stop, stats, meta, enrollment):
    windows = Windows()
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            pass
        collected = windows.collect(stats)
        final = stop.is_set()
        if collected:

            def report(rows=collected):
                return (dict(meta[key], **counts) for key, counts in rows)

            status = await asyncio.to_thread(batch, "live", report, expected_session=enrollment)
            if status is None:
                return
            if status == "unavailable":
                logging.warning("Unable to queue aggregate EVOLVE measurements")
        if final:
            return


@asynccontextmanager
async def observe(args, catalog, fleet, providers, controller):
    enrollment = await asyncio.to_thread(session)
    task = None
    if enrollment:
        try:
            meta = describe(args, catalog, fleet, providers, controller)
            if fleet.observer is None:
                fleet.observer = Outcomes(fleet.current.id, meta)
            stop = asyncio.Event()
            task = asyncio.create_task(record(stop, fleet.observer.stats, meta, enrollment))
        except (RuntimeError, ValueError, OSError, ImportError, TypeError, KeyError, AttributeError):
            logging.warning("EVOLVE measurements unavailable for this installation")
    try:
        yield
    finally:
        if task:
            stop.set()
            try:
                await task
            except (RuntimeError, ValueError, OSError, TypeError, KeyError):
                logging.warning("EVOLVE measurement delivery failed")
