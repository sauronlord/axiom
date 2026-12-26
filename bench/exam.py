"""The blind exam: python bench/exam.py [check] [group ...] [--engine <folder>] [-v] [--live]

About 60 questions on subjects used in no other script here, asked over HTTP as an agent would: short searches, the first three results
inspected with the same words, the first part of each opened. `check` proves every expected fact on its source instead.
--engine scores the engine and server in another folder. --live asks the web again instead of using kept replies and pages.
Only totals are printed, unless -v is given: whoever changes the engine should not see the misses.
"""
import asyncio, json, os, re, sys, time

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARGS = sys.argv[1:]
FOLDER = HOME
if "--engine" in ARGS:
    at = ARGS.index("--engine")
    FOLDER = os.path.abspath(ARGS[at + 1])
    del ARGS[at:at + 2]
sys.path.insert(0, FOLDER)
import httpx
import engine.search as search  # before bench/sources.py, which puts this folder first
import server
from engine.page import tokens
from exam_web import EXAM  # both stand beside this file, so another folder's copies are never used
from sources import keeping, remember

for m in (search, server):
    assert os.path.realpath(m.__file__).startswith(os.path.realpath(FOLDER) + os.sep), f"{m.__name__} comes from {m.__file__}"


async def check(groups):
    """Every expected fact must stand on the pages that prove it."""
    f, bad, room = keeping(), 0, asyncio.Semaphore(6)

    async def read(u):
        for _ in range(2):
            try:
                if "data.sec.gov" in u:
                    u, end = u.split("#end=")
                    rows = json.loads((await f.raw(u))[3])["units"]["USD"]
                    return " ".join(f"{x['val'] / 1e6:,.0f}" for x in rows if x["end"] == end and x["form"].startswith("10-K"))
                p = await asyncio.wait_for(f.page(u), 40)
                return "\n".join(f"{s.title}\n{s.content}" for s in p.slices) + p.text
            except Exception as e:
                why = f"{type(e).__name__} {str(e)[:70]}"
        print(f"  could not open {u}: {why}")
        return ""

    async def one(g, n, t):
        async with room:
            texts = [await read(u) for u in t[3]]
            return g, n, [x for x in t[1] if not any(re.search(x, y) for y in texts)]
    for g, n, lost in await asyncio.gather(*(one(g, n, t) for g, rows in EXAM.items() if not groups or g in groups for n, t in enumerate(rows))):
        if lost:
            bad += 1
            print("UNPROVEN", g, n, lost)
    print("unproven:", bad)
    await f.close()


async def play(groups, verbose, live):
    if not live:
        search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    todo = [(g, n, t) for g, rows in EXAM.items() if not groups or g in groups for n, t in enumerate(rows)]
    async with server.app.router.lifespan_context(server.app):
        kept = None
        if not live:
            kept = keeping()
            server.app.state.fetcher.raw = kept.raw
        web = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://127.0.0.1", timeout=60)
        room = asyncio.Semaphore(2)

        async def post(path, **body):
            t = time.monotonic()
            r = await web.post(path, json={"contract": "agent-search/1", **body})
            return r.json(), time.monotonic() - t

        async def ask(q, log):
            words, role = q if isinstance(q, tuple) else (q, None)
            found, took = await post("/find", query=words, **({"role": role} if role else {}))
            size, slow, got, lines = tokens(json.dumps(found)), took, [], []
            for r in found.get("results", [])[:3]:
                o, a = await post("/inspect", url=r["url"], query=words)
                size, slow, text = size + tokens(json.dumps(o)), max(slow, a), ""
                for x in o.get("outline", [])[:1]:
                    c, b = await post("/open", url=r["url"], slice_id=x["slice_id"])
                    text, slow = c.get("content", ""), max(slow, b)
                    size += tokens(json.dumps(c))
                got.append((r["url"], text))
                lines.append(f"        {r['url'][8:100]} > " + re.sub(r"\s+", " ", text)[-240:])
            log += [f"    {took:.0f}s {words}{' | ' + role if role else ''} {found.get('error', '')}", *lines]
            return got, size, took, slow

        async def one(g, n, t):
            async with room:
                log = []
                try:
                    rows = [await ask(q, log) for q in t[0]]
                except Exception as e:
                    return g, n, [f"crash {e!r}"[:160]], 0, 0, log
                every, wrong = [x for r in rows for x in r[0]], []
                for i, x in enumerate(t[1]):
                    # Each role has to see its own fact; other facts may turn up in any of the searches.
                    seen = [u for u, y in (rows[i][0] if g == "role" else every) if re.search(x, y)]
                    if not seen:
                        wrong.append(f"no {x[:50]}")
                    elif not any(re.search(t[2], u, re.I) for u in seen):
                        wrong.append(f"weak source for {x[:50]}")
                if (slow := max(r[3] for r in rows)) > 20:
                    wrong.append(f"slow {slow:.0f}s")
                return g, n, wrong, sum(r[1] for r in rows), max(r[2] for r in rows), log
        out = await asyncio.gather(*(one(*x) for x in todo))
        await web.aclose()
        if kept:
            await kept.close()
    middle = lambda rows: sorted(x[3] for x in rows)[len(rows) // 2]
    for g in dict.fromkeys(x[0] for x in out):
        rows = [x for x in out if x[0] == g]
        print(f"{g:9} {sum(not x[2] for x in rows):2} of {len(rows):2}   median {middle(rows):5} tokens   slowest find {max(x[4] for x in rows):.1f}s")
        for _, n, wrong, size, _, log in rows if verbose else ():
            if wrong:
                print(f"  MISSED {g} {n}: {wrong} ({size} tokens)", *log, sep="\n")
    if out:
        print(f"{'total':9} {sum(not x[2] for x in out):2} of {len(out):2}   median {middle(out):5} tokens   slowest find {max(x[4] for x in out):.1f}s", flush=True)


if __name__ == "__main__":  # the engine starts helper processes, which import this file again
    words = [x for x in ARGS if not x.startswith("-")]
    groups = [x for x in words if x != "check"]
    if unknown := set(groups) - set(EXAM):
        sys.exit(f"no such group: {', '.join(unknown)}. Groups: {', '.join(EXAM)}")
    asyncio.run(check(groups) if "check" in words else play(groups, "-v" in ARGS, "--live" in ARGS))
