"""Large pages are read in helper processes; when those fail, the page is still read."""
import asyncio
import os
import subprocess
import sys
import tempfile
import time

from engine.fetch import EngineError, Fetcher
from engine.workers import Workers

BIG = b"<html><body><h1>Tides</h1><p>High water is at 14:05.</p>" + b"<p>Notes about the harbour and its walls.</p>" * 4000 + b"</body></html>"


def where(*_):
    return os.getpid()


def die(*_):
    if os.getpid() != PARENT:
        os._exit(1)
    return "read in a thread"


def test_helpers_end_when_their_server_is_killed():
    code = ("import asyncio, os, time\n"
            "from engine.workers import Workers\n"
            "if __name__ == '__main__':\n"
            "    w = Workers(2); w.start(); time.sleep(2)\n"
            "    print(*w.pool._processes, flush=True); time.sleep(60)\n")
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "host.py"), "w").write(code)
        p = subprocess.Popen([sys.executable, os.path.join(d, "host.py")], stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": os.getcwd()})
        helpers = [int(x) for x in p.stdout.readline().split()]
        p.kill(); p.wait(); p.stdout.close()

    def alive(pid):
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    assert len(helpers) == 2
    for _ in range(50):
        if not any(map(alive, helpers)):
            return
        time.sleep(.1)
    raise AssertionError("helpers were left behind")


PARENT = int(os.environ.setdefault("ENGINE_TEST_PARENT", str(os.getpid())))


def test_large_pages_are_read_elsewhere_and_small_ones_here():
    async def go():
        w = Workers(1)
        try:
            page = await w.run(Fetcher.parse, len(BIG), "https://x.org/", "text/html", BIG, "utf-8")
            assert any("14:05" in s.content for s in page.slices)
            assert await w.run(where, len(BIG)) != os.getpid() and await w.run(where, 10) == os.getpid()
            try:
                await w.run(Fetcher.parse, len(BIG), "https://x.org/", "image/png", b"\x89PNG" + BIG, None)
                raise AssertionError("expected an error")
            except EngineError as e:
                assert e.code == "unsupported"
        finally:
            w.stop()
    asyncio.run(go())


def test_a_helper_that_dies_does_not_lose_the_page():
    async def go():
        w = Workers(1)
        try:
            assert await w.run(die, len(BIG)) == "read in a thread"
            assert await w.run(where, len(BIG)) != os.getpid()  # helpers are back
        finally:
            w.stop()
    asyncio.run(go())
