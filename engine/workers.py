"""Reads large pages in helper processes, because Python runs only one thread at a time and several searches often run at once."""
import asyncio
import logging
import multiprocessing
import os
import threading
import time
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor

log = logging.getLogger("engine")
NOW, SOON, LATER, IDLE = range(4)  # how urgent a piece of work is: a search is nearly done, a page someone waits for, a part of a PDF, a page whose reader has left
SMALL = bool(os.environ.get("AXIOM_SMALL"))  # a server with little memory, such as a free host: no helpers, one page at a time, smaller pages
BIG = 30_000  # bytes; smaller pages are read faster than they are handed over


def leave_with(parent):
    """Runs in each helper: ends it when the program that started it is gone, however that ended."""
    def watch():
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


class Workers:
    def __init__(self, most=None):
        self.most = most if most is not None else 0 if SMALL else max(0, min(8, (os.cpu_count() or 2) - 2))
        self.pool, self.lives = None, 3
        self.busy, self.waiting = [], []  # the urgency of each piece under way, and [(urgency now, its turn)] of the rest

    def start(self):
        """Starts the helpers ahead of the first search."""
        if self.most and not self.pool:
            self.pool = ProcessPoolExecutor(self.most, mp_context=multiprocessing.get_context("spawn"), initializer=leave_with, initargs=(os.getpid(),))
            for _ in range(self.most):
                self.pool.submit(warm).add_done_callback(lambda f: f.cancelled() or f.exception())

    async def run(self, work, size, *args, urgent=lambda: SOON):
        """work(*args) in a helper, or in a thread when it is small or the helpers are not available.
        `urgent()` is asked again each time a helper is free, since a page matters less once its reader has left."""
        if not self.most and not SMALL or size <= BIG:
            return await asyncio.to_thread(work, *args)
        turn = asyncio.get_running_loop().create_future()
        self.waiting.append((urgent, turn))
        self.next()
        try:
            level = await turn
        except asyncio.CancelledError:
            self.waiting = [w for w in self.waiting if w[1] is not turn]
            if turn.done() and not turn.cancelled():
                self.busy.remove(turn.result())
                self.next()
            raise
        if SMALL:
            return await self.alone(level, work, *args)
        try:
            return await self.help(work, *args)
        finally:
            self.busy.remove(level)
            self.next()

    async def alone(self, level, work, *args):
        """The only page being read. Its turn lasts until the thread is really done, also when the caller leaves earlier, so that pages never pile up in memory."""
        def over(_=None):
            self.busy.remove(level)
            self.next()
        if level == IDLE:
            over()
            raise RuntimeError("Nobody is waiting for this page any more.")
        job = asyncio.ensure_future(asyncio.to_thread(work, *args))
        job.add_done_callback(lambda t: (over(), t.cancelled() or t.exception()))
        return await asyncio.shield(job)

    def next(self):
        """Gives the free helpers to whatever is most urgent. Two are kept from PDFs and forgotten pages, which take long."""
        while self.waiting and len(self.busy) < max(1, self.most):
            level, n = min((urgent(), n) for n, (urgent, _) in enumerate(self.waiting))
            if level >= LATER and self.busy and sum(b >= LATER for b in self.busy) >= self.most - 2:
                return
            _, turn = self.waiting.pop(n)
            if not turn.done():
                self.busy.append(level)
                turn.set_result(level)

    async def help(self, work, *args):
        if self.most:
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
