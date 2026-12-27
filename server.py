"""HTTP engine for agents: /find, /inspect and /open (contract agent-search/1)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(HERE, ".venv", *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
if __name__ == "__main__" and os.path.exists(VENV) and os.path.realpath(sys.prefix) != os.path.realpath(os.path.join(HERE, ".venv")):
    if os.name == "nt":  # there, the new program would leave the window it was started in
        import subprocess
        sys.exit(subprocess.run([VENV, *sys.argv]).returncode)
    os.execv(VENV, [VENV, *sys.argv])  # so plain `python3 server.py` finds its packages

import argparse
import asyncio
import json
import logging
import re
import time
from collections import Counter
from contextlib import asynccontextmanager
from typing import Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from engine.answer import ask, not_yet, read_page, unknown
from engine.fetch import CALL_SECONDS, LARGE_SECONDS, EngineError, Fetcher
from engine.page import tokens
from engine.library import companies, load_products, release_dates
from engine.rank import best_line, get_slice, missing_names, outline as make_outline, role_view
from engine.prizes import load as load_prizes
from engine.search import asked_as, find
from engine.workers import SMALL

CONTRACT = "agent-search/1"
OUTLINE = 3  # the contract allows 200, but every line costs the agent, and the best parts come first
SURE = 2  # parts listed when the first one is the exact place


def brief(slice_id):
    """The same id without the words in it: "t19-page-6-table-4~9" is "t19~9". The title already says what the part is."""
    return "+".join(re.sub(r"^([a-z]\d+)-[^~]*", r"\1", x) for x in slice_id.split("+"))


def listing(outline):
    if outline and "~" in outline[0]["slice_id"]:
        outline = outline[:SURE]
    return [s | {"slice_id": brief(s["slice_id"])} for s in outline]
STATUS = {"unsupported": 400, "blocked": 403, "not_found": 404, "internal": 502}


class Strict(BaseModel):
    model_config = ConfigDict(strict=True)


class Account(Strict):
    username: str = ""
    password: str = Field("", repr=False)
    login_url: str = ""
    cookie: str = Field("", repr=False)


class Freshness(Strict):
    max_age_days: int = Field(gt=0, le=100_000)


class Source(Strict):
    search_url: str


class Call(Strict):
    contract: str
    account: Optional[Account] = None


class Find(Call):
    query: str
    role: Optional[str] = None
    freshness: Optional[Freshness] = None
    source: Optional[Source] = None


class Inspect(Call):
    url: str
    query: str


class Open(Call):
    url: str
    slice_id: str


@asynccontextmanager
async def life(app):
    app.state.fetcher = Fetcher()
    app.state.fetcher.workers.start()
    early = [asyncio.create_task(load(app.state.fetcher.client)) for load in (load_prizes, companies, load_products)]  # so that the first question about one need not wait
    for t in early:
        t.add_done_callback(lambda t: t.cancelled() or t.exception())
    yield
    await app.state.fetcher.close()


app = FastAPI(title="Agent search engine", lifespan=life)


def fail(code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, STATUS[code])


@app.exception_handler(EngineError)
async def engine_error(_, e):
    return fail(e.code, e.message)


@app.exception_handler(RequestValidationError)
async def bad_request(_, e):
    # Field names only: the values may hold a password.
    where = ", ".join(".".join(map(str, x["loc"][1:])) for x in e.errors()[:5])
    return fail("unsupported", f"The request does not match {CONTRACT}. Check: {where or 'body'}.")


@app.exception_handler(Exception)
async def crash(_, e):
    logging.getLogger("engine").error("unexpected %s", type(e).__name__)
    return fail("internal", "The engine hit an unexpected problem.")


def check(call):
    if call.contract != CONTRACT:
        raise EngineError("unsupported", f"Only contract {CONTRACT} is supported.")
    return call.account.model_dump() if call.account else None


async def within(seconds, job, large=lambda: False):
    """Runs the job, for longer than `seconds` only when `large` says that a large source is on its way."""
    task = asyncio.ensure_future(job)
    try:
        if not (await asyncio.wait({task}, timeout=seconds))[0] and large():
            await asyncio.wait({task}, timeout=LARGE_SECONDS - seconds)
        if task.done():
            return task.result()
        raise EngineError("internal", "The site is too slow to answer in time. Asking again may work.")
    finally:
        task.cancel()


def size(x):
    return len(json.dumps(x, ensure_ascii=False).encode())


HOME_NAMES = {"127.0.0.1", "localhost", "::1"}


def names():
    """The addresses this server answers to: this computer, and when it is deployed, its own public name. Render says what that is."""
    given = f"{os.environ.get('AXIOM_PUBLIC_HOST', '')},{os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')}"
    return HOME_NAMES | {x.strip().lower() for x in given.split(",") if x.strip()}


@app.middleware("http")
async def only_here(req: Request, call_next):
    """This server is for programs on this computer, or for callers of its own public name. A web page elsewhere may not call it, or show the demo in a frame, and so spend its searches."""
    host = req.headers.get("host", "")
    try:
        ours = urlsplit("//" + host).hostname in names()
    except ValueError:
        ours = False
    if not ours or "origin" in req.headers and urlsplit(req.headers["origin"]).netloc != host or req.headers.get("sec-fetch-site") == "cross-site" and req.method != "GET":
        return fail("blocked", "Only programs and pages on this computer may use this server." if names() == HOME_NAMES else "This server answers only at its own address.")
    reply = await call_next(req)
    reply.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    reply.headers["X-Frame-Options"] = "DENY"
    return reply


ROOM = {"/demo/ask": 1, "/find": 2, "/inspect": 3, "/open": 3, "/demo/compare": 2} if SMALL else {}  # calls a small server takes at once
UNDER_WAY = Counter()


class Room:
    """On a small server, says "busy" at once rather than running out of memory. A call counts until its last byte is sent."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path")
        if scope["type"] != "http" or path not in ROOM:
            return await self.app(scope, receive, send)
        if UNDER_WAY[path] >= ROOM[path]:
            return await JSONResponse({"error": {"code": "internal", "message": "This free server is busy with other questions. Please try again in a few seconds."}}, 503, {"Retry-After": "5"})(scope, receive, send)
        UNDER_WAY[path] += 1
        try:
            await self.app(scope, receive, send)
        finally:
            UNDER_WAY[path] -= 1


app.add_middleware(Room)

CALLS = os.environ.get("ENGINE_CALL_LOG")  # a file name turns on a private record of practice calls, for finding out what went wrong


@app.middleware("http")
async def record(req: Request, call_next):
    if not CALLS or req.url.path not in ("/find", "/inspect", "/open"):
        return await call_next(req)
    began, body = time.monotonic(), await req.body()
    reply = await call_next(req)
    text = b"".join([part async for part in reply.body_iterator])
    try:
        asked = json.loads(body)
        if isinstance(asked, dict) and asked.get("account"):
            asked["account"] = "given"  # sign-in details are never written down
        with open(CALLS, "a") as f:
            f.write(json.dumps({"path": req.url.path, "seconds": round(time.monotonic() - began, 1), "asked": asked, "reply": json.loads(text)}) + "\n")
    except (ValueError, OSError):
        pass
    return Response(text, reply.status_code, dict(reply.headers))


@app.post("/find")
async def do_find(r: Find, req: Request):
    account = check(r)
    results = await within(CALL_SECONDS, find(req.app.state.fetcher, r.query, r.role, r.freshness and r.freshness.max_age_days,
                                    r.source and r.source.search_url, account))
    return {"results": results}


def not_there(page, query):
    gone = missing_names(page, query)
    if not gone:
        return []
    names = " or ".join(f'"{x[:60]}"' for x in gone[:3])
    return [{"code": "other", "detail": f"The text read from this page never mentions {names}, so the parts listed may be about something else."}]


def parts_and_gaps(page, query, view, dates):
    """(the parts to list, warnings about names the page never uses)"""
    return listing(make_outline(page, view, OUTLINE, dates)), not_there(page, query)


@app.post("/inspect")
async def do_inspect(r: Inspect, req: Request):
    account = check(r)

    async def read():
        fetcher = req.app.state.fetcher
        page, dates = await asyncio.gather(fetcher.page(r.url, account), release_dates(fetcher.client, r.query))
        # The exact sentence or row first, then whole sections, best match first.
        return page, *await fetcher.aside(parts_and_gaps, page, r.query, role_view(r.query, asked_as(r.url, r.query)), dates)
    page, outline, gone = await within(CALL_SECONDS, read(), lambda: req.app.state.fetcher.large(r.url, account))
    warnings = page.warnings + gone
    while outline and size([outline, warnings]) > 60_000:
        outline.pop()
    shown = sum("~" not in s["slice_id"] for s in outline)
    if shown < len(page.slices):
        note = {"code": "other", "detail": f"Best {len(outline)} of {len(page.slices)} parts. Another query shows others."}
        warnings.append(note)
    return {"outline": outline, "warnings": warnings}


@app.post("/open")
async def do_open(r: Open, req: Request):
    account = check(r)
    page = await within(CALL_SECONDS, req.app.state.fetcher.page(r.url, account), lambda: req.app.state.fetcher.large(r.url, account))
    s = get_slice(page, r.slice_id)
    if not s:
        raise EngineError("not_found", "No such slice. Call /inspect again for current slice IDs.")
    content, warnings = s.content, list(page.warnings)
    if len(content.encode()) > 200_000:
        content = content.encode()[:200_000].decode("utf-8", "ignore")
        warnings.append({"code": "partial", "detail": "This part is very large, so its end was cut off."})
    while size(content) > 250_000:
        content = content[:len(content) * 9 // 10]
    return {"slice_id": r.slice_id, "kind": s.kind, "content": content, "date": page.date, "warnings": warnings}


class Compare(Strict):
    url: str
    query: str
    slice_id: Optional[str] = None  # a passage already picked by /demo/ask
    line: Optional[str] = None


class Ask(Strict):
    query: str = Field(min_length=2, max_length=390)


@app.get("/")
async def front():
    return RedirectResponse("/demo")


@app.get("/demo")
async def demo():
    return FileResponse(os.path.join(HERE, "web", "index.html"), media_type="text/html", headers={"Cache-Control": "no-cache"})


app.mount("/demo/assets", StaticFiles(directory=os.path.join(HERE, "web")))


@app.post("/demo/compare")
async def compare(r: Compare, req: Request):
    """The whole page next to the slice an agent would open."""
    page = await within(CALL_SECONDS, req.app.state.fetcher.page(r.url), lambda: req.app.state.fetcher.large(r.url))
    outline = await asyncio.to_thread(make_outline, page, r.query, OUTLINE)
    if not outline:
        raise EngineError("not_found", "There is nothing readable on that page.")
    s, title = get_slice(page, r.slice_id) if r.slice_id else None, None
    line = r.line if s and r.line and r.line in s.content else None
    if line:
        return view(page, r.query, s, s.title, line, tokens(json.dumps(outline)))
    got = await asyncio.to_thread(read_page, page, r.query)
    if not got:
        s = get_slice(page, outline[0]["slice_id"])
        return view(page, r.query, s, s.title, best_line(page, r.query, s), tokens(json.dumps(outline)), found=False)
    return view(page, r.query, got["slice"], got["slice"].title, got["line"], tokens(json.dumps(outline)), got["sure"], got["note"], got["name"])


def view(page, query, s, title, line, outline_tokens, found=True, note=None, name=None):
    """Everything the page needs to draw a document with one passage marked in it."""
    parts, room = [], 400_000  # what the viewer draws; the engine itself always reads everything
    for p in page.slices:
        room -= len(p.content)
        if room < 0 and p.slice_id != s.slice_id.split("~")[0]:
            continue
        parts.append({"id": p.slice_id, "title": p.title, "kind": p.kind, "content": p.content})
    return {"parts": parts, "cut": len(parts) < len(page.slices), "title": page.title, "url": page.url, "found": found, "note": note, "name": name, "date": page.date, "warnings": page.warnings + not_there(page, query), "missing": missing_names(page, query) if unknown(page, query) else [], "full": page.raw[:400_000], "full_tokens": tokens(page.raw),
            "slice": {"slice_id": s.slice_id, "title": title, "kind": s.kind, "content": s.content, "line": line}, "slice_tokens": s.tokens,
            "outline_tokens": outline_tokens}


@app.post("/demo/ask")
async def ask_the_web(r: Ask, req: Request):
    """Answers a question with no link. Sends one JSON line for each step as it happens, then the result."""
    steps = asyncio.Queue()
    refused = []

    def tell(step, *what):
        if step == "refused":
            refused.append(what)
        else:
            steps.put_nowait({"step": step, "what": what})

    async def work():
        try:
            best, sources, count = await within(40, ask(req.app.state.fetcher, r.query, tell))
            out = {"best": sources.index(best) if best else None, "kind": count["kind"], "full_tokens": count["full"], "read_tokens": count["read"], "answer_tokens": sum(s["open"].tokens for s in sources if s["open"]),
                   "not_yet": not_yet(r.query), "fallback": bool(refused) and bool(sources), "refused": None if sources or not refused else "limit" if any(w == "limit" for _, w in refused) else "failed",
                   "sources": [{k: s[k] for k in ("url", "host", "title", "date", "line", "verdict")} | {"slice_id": s["open"].slice_id if s["open"] else None, "kind": s["open"].kind if s["open"] else None} for s in sources]}
            if best:
                out["view"] = await asyncio.to_thread(view, best["page"], r.query, best["open"], best["open"].title, best["line"], best["outline_tokens"], True, best["note"], best["name"])
            steps.put_nowait({"done": out})
        except EngineError as e:
            steps.put_nowait({"error": {"code": e.code, "message": e.message}})
        except Exception as e:
            logging.getLogger("engine").error("unexpected %s", type(e).__name__)
            steps.put_nowait({"error": {"code": "internal", "message": "The search hit an unexpected problem."}})

    async def lines():
        job = asyncio.create_task(work())
        try:
            while True:
                step = await steps.get()
                yield json.dumps(step, ensure_ascii=False) + "\n"
                if "step" not in step:
                    return
        finally:
            job.cancel()  # the reader has gone or is finished
    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


def load_env():
    path = os.path.join(HERE, ".env")
    if os.path.exists(path):
        for line in open(path):
            k, eq, v = line.strip().partition("=")
            if eq and not k.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


if __name__ == "__main__":
    import uvicorn
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8787))
    a.add_argument("--host", default=os.environ.get("AXIOM_BIND") or "127.0.0.1", help="0.0.0.0 only inside a container")
    a = a.parse_args()
    load_env()
    print(f"Axiom is starting. Open http://127.0.0.1:{a.port}/demo", flush=True)
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
