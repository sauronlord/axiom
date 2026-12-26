"""Reads large pages in helper processes, because Python runs only one thread at a time and several searches often run at once."""
import asyncio
import logging
import multiprocessing
import os
import threading
import time
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor

log = logging.getLogger("engine")
BIG = 100_000  # bytes; smaller pages are read faster than they are handed over


def leave_with(parent):
    """Runs in each helper: ends it when the program that started it is gone, however that ended."""
    def watch():
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


class Workers:
    def __init__(self, most=None):
        self.most = most if most is not None else max(0, min(6, (os.cpu_count() or 2) - 2))
        self.pool, self.lives = None, 3

    def start(self):
        """Starts the helpers ahead of the first search."""
        if self.most and not self.pool:
            self.pool = ProcessPoolExecutor(self.most, mp_context=multiprocessing.get_context("spawn"), initializer=leave_with, initargs=(os.getpid(),))
            for _ in range(self.most):
                self.pool.submit(warm).add_done_callback(lambda f: f.cancelled() or f.exception())

    async def run(self, work, size, *args):
        """work(*args) in a helper, or in a thread when it is small or the helpers are not available."""
        if self.most and size > BIG:
            pool = self.pool
            try:
                self.start()
                pool = self.pool
                job = pool.submit(work, *args)
            except (OSError, RuntimeError) as e:  # helpers cannot be started here, or one died and took the others along
                self.failed(e, pool)
            else:
                try:
                    return await asyncio.wrap_future(job)
                except BrokenExecutor as e:  # a helper died, for example for lack of memory
                    self.failed(e, pool)
        return await asyncio.to_thread(work, *args)

    def failed(self, why, pool):
        if pool is not self.pool:
            return  # another page has already dealt with it
        log.warning("page helpers failed (%s), so this page is read in a thread", type(why).__name__)
        self.stop()
        self.lives -= 1
        if self.lives <= 0:
            self.most = 0

    def stop(self):
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.pool = None


def warm():
    from . import fetch  # noqa: F401  (loading it is the slow part)
    time.sleep(.2)  # long enough that every helper gets one of these
