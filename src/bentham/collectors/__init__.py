"""Collectors turn what an agent does (processes, sockets, transcripts, LLM traffic) into events. Each exposes `async def run(add)`."""
import asyncio

from . import kiro, net, procs, proxy, transcript


async def run_all(add):
    """Run every collector concurrently, forever.

    Args:
        add: The coroutine that stores an event (:meth:`bentham.store.Store.add`).
    """
    await asyncio.gather(*(m.run(add) for m in (procs, net, transcript, kiro, proxy)))
