"""Shows what the engine extracts from hard formats: python bench/probe.py"""
import asyncio, sys
sys.path.insert(0, ".")
from engine.fetch import Fetcher
from engine.rank import rank_slices
CASES = [
    ("pdf 2-col", "https://arxiv.org/pdf/1706.03762", "BLEU score of the big Transformer on English to German"),
    ("pdf form", "https://www.irs.gov/pub/irs-pdf/p1040tt.pdf", "tax for single filer income 50,000"),
    ("big table", "https://en.wikipedia.org/wiki/List_of_countries_and_dependencies_by_population", "population of Iceland"),
    ("chart svg", "https://en.wikipedia.org/wiki/World_population", "world population 1950"),
    ("price table", "https://developers.cloudflare.com/workers/platform/pricing/", "additional million requests cost"),
]
async def main():
    f = Fetcher()
    async def one(c):
        try: return await f.page(c[1])
        except Exception as e: return e
    for c, p in zip(CASES, await asyncio.gather(*map(one, CASES))):
        print("=====", c[0], c[2])
        if isinstance(p, Exception): print(repr(p)); continue
        kinds = {k: sum(s.kind == k for s in p.slices) for k in ("section", "table", "chart")}
        print(kinds, p.date, [w["code"] for w in p.warnings])
        for sc, s in rank_slices(p, c[2])[:2]:
            print(f"-- {sc:.1f} {s.slice_id} {s.tokens}t | {s.title}\n{s.content[:700]}")
    await f.close()
asyncio.run(main())
