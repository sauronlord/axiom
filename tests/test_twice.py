"""A connection that hangs is tried once more; one that answers is not."""
import asyncio
import httpx
import pytest
from engine import fetch
from engine.fetch import EngineError, Fetcher

PAGE = b"<html><head><title>Zorq</title></head><body><main><p>" + b"Zorq is a town by the sea with a long history of boats. " * 40 + b"</p></main></body></html>"


def play(monkeypatch, plan, url="https://a.test/x", account=None):
    monkeypatch.setattr(fetch, "AGAIN", .1)
    asked = []

    async def raw(self, url, account=None, method="GET", data=None, jar=None, until=None, job=None):
        asked.append(url)
        wait, starts, bad = plan[min(len(asked), len(plan)) - 1]
        job["started"] = job.get("started") or starts
        await asyncio.sleep(wait)
        if bad:
            raise bad
        return url, 200, "text/html", PAGE, "utf-8"
    monkeypatch.setattr(Fetcher, "raw", raw)

    async def go():
        f = Fetcher()
        try:
            return await asyncio.wait_for(f.page(url), 3)
        finally:
            await f.close()
    return asyncio.run(go()), asked


def test_a_hanging_page_is_asked_for_again(monkeypatch):
    page, asked = play(monkeypatch, [(30, False, None), (0, True, None)])
    assert "town by the sea" in page.text and len(asked) == 2


def test_a_dropped_connection_is_tried_again(monkeypatch):
    page, asked = play(monkeypatch, [(0, False, httpx.ConnectError("x")), (0, True, None)])
    assert "town by the sea" in page.text and len(asked) == 2


def test_a_page_that_answers_or_arrives_slowly_is_asked_for_once(monkeypatch):
    assert len(play(monkeypatch, [(0, True, None)])[1]) == 1 and len(play(monkeypatch, [(.3, True, None)])[1]) == 1


def test_wikipedia_is_never_asked_twice(monkeypatch):
    assert len(play(monkeypatch, [(.3, False, None)], "https://en.wikipedia.org/wiki/Zorq")[1]) == 1


def test_two_failures_are_reported(monkeypatch):
    with pytest.raises(EngineError):
        play(monkeypatch, [(0, False, httpx.ConnectError("x"))])
