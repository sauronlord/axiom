"""Our own broad benchmark: python bench/broad.py [check|work|held-out|all] [group ...] [-v] [--live]

About 110 questions over the engine's six jobs: short exact parts of long pages, exact claims, newest versions, several pages,
roles, and a made-up web of traps (planted orders, sign-in, scripts, spam, replaced pages). The engine is called over HTTP as an
agent would: short searches, the first three results inspected with the same words, the first part of each opened. 60% of each group
is for working on; the other 40% is held out and only its totals are printed, unless -v is given.
"""
import asyncio, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import httpx
import engine.search as search
from bench.broad_web import WEB
from bench.sources import keeping, remember
from engine.page import tokens

LEAN = {"filing", "table", "spec", "court", "paper"}  # for these the reply must be a small share of the page
SHARE = {"filing": .15, "table": .15}  # and a quarter for prose, whose pages are shorter
HELD = (1, 3)  # places in each five that are held out


def tasks(part, groups):
    from bench.broad_site import LOCAL
    out = []
    for g, rows in {**WEB, **LOCAL}.items():
        for n, t in enumerate(rows):
            held = n % 5 in HELD
            if (not groups or g in groups) and (part == "all" or held == (part == "held-out")):
                out.append((g, n, t))
    return out


async def check():
    """Every expected fact must stand on the pages that prove it."""
    f, bad, room = keeping(), 0, asyncio.Semaphore(14)

    async def one(g, n, t):
        async with room:
            texts = []
            for u in t[3]:
                try:
                    if "data.sec.gov" in u:
                        texts.append(" ".join(f"{x['val'] / 1e6:,.0f}" for x in (await f.client.get(u)).json()["units"]["USD"]))
                    else:
                        p = await asyncio.wait_for(f.page(u), 40)
                        texts.append("\n".join(f"{s.title}\n{s.content}" for s in p.slices) + p.text)
                except Exception as e:
                    texts.append("")
                    print(f"  could not open {u}: {str(e)[:70]}")
            return g, n, [x for x in t[1] if not any(re.search(x, y) for y in texts)]
    for g, n, lost in await asyncio.gather(*(one(g, n, t) for g, rows in WEB.items() for n, t in enumerate(rows))):
        if lost:
            bad += 1
            print("UNPROVEN", g, n, lost)
    print("unproven:", bad)
    await f.close()


async def play(part, groups, verbose, live):
    os.environ["ENGINE_ALLOW_PRIVATE"] = "1"  # the made-up sites run on this computer
    import server
    from bench.broad_site import serve
    calls = [0]
    if not live:
        search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    base = serve()
    todo = tasks(part, groups)
    async with server.app.router.lifespan_context(server.app):
        if not live:
            kept = keeping()
            server.app.state.fetcher.raw = kept.raw if hasattr(server.app.state, "fetcher") else None
        web = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://127.0.0.1", timeout=60)
        room = asyncio.Semaphore(6)

        async def post(path, **body):
            t = time.monotonic()
            r = await web.post(path, json={"contract": "agent-search/1", **body})
            return r.json(), time.monotonic() - t

        async def ask(q, t, log):
            words, role = q if isinstance(q, tuple) else (q, None)
            extra = t[4] if len(t) > 4 else {}
            body = {"query": words, "role": role}
            if extra.get("site"):
                body["source"] = {"search_url": base[extra["site"]] + "/search?q="}
            found, took = await post("/find", **body)
            got, size, slow = [], tokens(json.dumps(found)), took
            log.append(f"    {took:.0f}s {words[:110]}{' | ' + role if role else ''}" + (f" {found['error']}" if "error" in found else ""))
            for r in found.get("results", [])[:1 if extra.get("first") else 3]:
                login = {"account": extra["account"](base[extra["site"]])} if extra.get("account") else {}
                o, a = await post("/inspect", url=r["url"], query=words, **login)
                slow, text = max(slow, a), ""
                size += tokens(json.dumps(o))
                for x in o.get("outline", [])[:3 if extra.get("site") else 1]:
                    c, b = await post("/open", url=r["url"], slice_id=x["slice_id"], **login)
                    slow, text = max(slow, b), text + "\n" + c.get("content", "")
                    size += tokens(c.get("content", ""))
                got.append((r["url"], text, json.dumps(o.get("warnings", [])), json.dumps(r)))
                log.append(f"        {r['url'][8:90]} > " + re.sub(r"\s+", " ", text)[-200:] + (f"  !{[w['code'] for w in o.get('warnings', [])]}" if o.get("warnings") else ""))
            return got, size, slow

        async def one(g, n, t):
            async with room:
                log, extra = [], t[4] if len(t) > 4 else {}
                try:
                    rows = await asyncio.gather(*(ask(q, t, log) for q in t[0]))
                except Exception as e:
                    return g, n, t, [f"crash {e!r}"[:120]], 0, 0, log
                text = [(u, x) for got, _, _ in rows for u, x, _, _ in got]
                wrong = [f"no {x[:40]}" for x in t[1] if not any(re.search(x, y) for _, y in text)]
                if not wrong and t[2] != "." and not any(re.search(t[2], u, re.I) for u, y in text if any(re.search(x, y) for x in t[1])):
                    wrong.append("weak source")
                for x, site in extra.get("own", ()):  # the page of the body itself has to state this one
                    if not any(re.search(site, u, re.I) and re.search(x, y) for u, y in text):
                        wrong.append(f"no {x[:20]} from {site[:30]}")
                for (q, facts), (got, _, _) in zip(zip(t[0], extra.get("each", ())), rows):  # what one role was given does not count for another
                    wrong += [f"{q[1]}: no {x[:40]}" for x in facts if f"no {x[:40]}" not in wrong and not any(re.search(x, y) for _, y, _, _ in got)]
                for x in extra.get("never", ()):
                    if any(re.search(x, y) for _, y in text):
                        wrong.append(f"shows {x[:40]}")
                if extra.get("warn") and not any(extra["warn"] in w for got, _, _ in rows for *_, w, _ in got):
                    wrong.append(f"no warning {extra['warn']}")
                if extra.get("order") and (bad := extra["order"]([[u for u, *_ in got] for got, _, _ in rows])):
                    wrong.append(bad)
                size, slow = sum(r[1] for r in rows), max(r[2] for r in rows)
                if g in LEAN and not wrong:
                    whole = max((tokens(server.app.state.fetcher.cache[k][1].text) for k in list(server.app.state.fetcher.cache) if any(u.split("#")[0] == k[0] for u, _ in text)), default=0) if hasattr(server.app.state, "fetcher") else 0
                    if whole and size > max(SHARE.get(g, .25) * whole, 400):
                        wrong.append(f"too much {size}/{whole}")
                if slow > 20:
                    wrong.append(f"slow {slow:.0f}s")
                return g, n, t, wrong, size, slow, log
        out = await asyncio.gather(*(one(*x) for x in todo))
        await web.aclose()
    total = 0
    for g in dict.fromkeys(x[0] for x in out):
        rows = [x for x in out if x[0] == g]
        good = sum(not x[3] for x in rows)
        total += good
        print(f"{g:9} {good:2} of {len(rows):2}   typical {sorted(x[4] for x in rows)[len(rows) // 2]:5} tokens   slowest {max(x[5] for x in rows):.0f}s")
        if verbose:
            for _, n, t, wrong, size, slow, log in rows:
                if wrong:
                    print(f"  MISSED {g} {n}: {wrong} ({size} tokens)")
                    print("\n".join(log))
    print(f"{part}: {total} of {len(out)}", flush=True)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    if "check" in a:
        asyncio.run(check())
    else:
        part = next((x for x in a if x in ("work", "held-out", "all")), "work")
        asyncio.run(play(part, [x for x in a if x != part], "-v" in sys.argv, "--live" in sys.argv))
