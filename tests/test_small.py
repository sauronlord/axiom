"""The mode for a server with little memory. It is off unless AXIOM_SMALL is set."""
import asyncio
import threading
import time

import httpx
import pytest

import engine.fetch as fetch
import engine.workers as workers
import server
from engine.fetch import EngineError, Fetcher


def test_it_is_off_on_a_computer():
    assert not workers.SMALL and not server.ROOM and fetch.MAX_BYTES == fetch.MAX_PDF_BYTES == 40_000_000


def test_one_page_at_a_time_even_when_callers_leave(monkeypatch):
    monkeypatch.setattr(workers, "SMALL", True)
    now, most, lock = [0], [0], threading.Lock()

    def work():
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(.05)
        with lock:
            now[0] -= 1
        return "read"

    async def go():
        w = workers.Workers(0)
        jobs = [asyncio.create_task(w.run(work, 10**6)) for _ in range(6)]
        await asyncio.sleep(.02)
        jobs[0].cancel()
        jobs[3].cancel()
        out = await asyncio.gather(*jobs, return_exceptions=True)
        assert out.count("read") == 4 and not w.busy and not w.waiting
        with pytest.raises(RuntimeError):
            await w.run(work, 10**6, urgent=lambda: workers.IDLE)
        assert not w.busy and await w.run(work, 10**6) == "read"
    asyncio.run(go())
    assert most[0] == 1


def test_a_page_is_cut_and_a_large_pdf_is_refused(monkeypatch):
    monkeypatch.setattr(fetch, "SMALL", True)
    monkeypatch.setattr(fetch, "MAX_BYTES", 20_000)
    monkeypatch.setattr(fetch, "MAX_PDF_BYTES", 30_000)
    monkeypatch.setattr(fetch, "KEPT_BYTES", 30_000)

    async def public(url):
        pass
    monkeypatch.setattr(fetch, "check_url", public)

    def site(req):
        if req.url.path.endswith(".pdf"):
            return httpx.Response(200, content=b"%PDF-" + b"x" * 40_000, headers={"content-type": "application/pdf"})
        return httpx.Response(200, html="<h1>Pumps</h1>" + "<p>The inlet filter is cleaned every month.</p>" * 2000)

    async def go():
        f = Fetcher()
        await f.client.aclose()
        f.client = httpx.AsyncClient(transport=httpx.MockTransport(site))
        with pytest.raises(EngineError, match="small server"):
            await f.page("https://a.example/big.pdf")
        page = await f.page("https://a.example/long")
        assert any(w["code"] == "partial" for w in page.warnings) and "inlet filter" in page.text
        for n in range(5):
            await f.page(f"https://a.example/{n}")
        assert len(f.cache) < 4
        await f.close()
    asyncio.run(go())


def test_it_says_busy(monkeypatch):
    monkeypatch.setattr(server, "ROOM", {"/find": 1})

    async def slow(*_):
        await asyncio.sleep(.2)
        return []
    monkeypatch.setattr(server, "find", slow)

    async def go():
        server.app.state.fetcher = None
        async with httpx.AsyncClient(transport=httpx.ASGITransport(server.app), base_url="http://127.0.0.1") as c:
            ask = lambda: c.post("/find", json={"contract": "agent-search/1", "query": "x"})
            both = await asyncio.gather(ask(), ask())
            assert sorted(r.status_code for r in both) == [200, 503]
            assert (await ask()).status_code == 200 and not +server.UNDER_WAY
    asyncio.run(go())
