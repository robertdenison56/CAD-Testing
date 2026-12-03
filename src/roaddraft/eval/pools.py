"""Worker pools that end with the process that started them (2026-12-01).

A Python 3.9 worker pool's processes hold both ends of their job queue, so when the run
that started them is killed (a chain stopped and relaunched, a session that hit its limit)
they never see the queue close: they sit under launchd for good, keeping the memory they
had grown to.  On the 16 GB Mac those leftovers, billed to Claude, were part of what ran it
out of memory on Nov 30 and Dec 1.  Every pool here starts each worker with a thread that
watches its parent and ends the worker once the parent is gone.

``process_pool(n)`` is a ``ProcessPoolExecutor``; ``spawn_pool(n)`` a ``multiprocessing``
pool with the spawn start method.  Both are used as context managers, as before.

Both also go through the memory guard (``roaddraft.memguard``, added later on Dec 1): the
pool waits until there is memory to start, takes only the workers that fit (``--workers 5``
may run fewer), and a watcher pauses the run, and at the last ends it, before the Mac runs
out of memory.
"""
from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ProcessPoolExecutor

WATCH_EVERY = 1.0  # seconds between looks at the parent


def _watch_parent(parent: int) -> None:
    """Pool initializer: end this worker as soon as ``parent`` is no longer its parent."""
    def watch() -> None:
        while True:
            if os.getppid() != parent:
                os._exit(1)
            time.sleep(WATCH_EVERY)
    threading.Thread(target=watch, name="parent-watch", daemon=True).start()


def _ready(workers: int) -> int:
    """Wait for memory to start, start this job's watcher, and the workers that fit."""
    from roaddraft import memguard
    memguard.wait_for_memory()
    memguard.guard()
    return memguard.fit_workers(workers)


def process_pool(workers: int) -> ProcessPoolExecutor:
    """A ``ProcessPoolExecutor`` of up to ``workers`` processes that end with this one."""
    return ProcessPoolExecutor(max_workers=_ready(workers), initializer=_watch_parent,
                               initargs=(os.getpid(),))


def spawn_pool(jobs: int):
    """A spawn-method ``multiprocessing`` pool of up to ``jobs`` processes that end with this
    one."""
    from multiprocessing import get_context
    return get_context("spawn").Pool(_ready(jobs), initializer=_watch_parent,
                                     initargs=(os.getpid(),))
