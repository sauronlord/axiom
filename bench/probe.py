"""Shows what the engine extracts from hard formats: python bench/probe.py"""
import asyncio, re, sys, time
sys.path.insert(0, ".")
from engine.fetch import Fetcher
from engine.page import tokens
from engine.rank import get_slice, outline
CASES = [  # name, page, question, text the first slice must hold
    ("pdf table", "https://arxiv.org/pdf/1706.03762", "BLEU score of the big Transformer on English to German", r"28\.4"),
    ("pdf 2-col table", "https://arxiv.org/pdf/1512.03385", "ResNet-152 single-model top-5 error on ImageNet validation", r"4\.49"),
    ("pdf 2-col prose", "https://arxiv.org/pdf/1512.03385", "relative improvement on the COCO object detection dataset", r"28% relative improvement"),
    ("pdf long", "https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf", "definition of least privilege", r"(?i)least privilege"),
    ("big table", "https://en.wikipedia.org/wiki/List_of_countries_and_dependencies_by_population", "population of Iceland", r"Iceland \|.{0,30}39\d,\d{3}|Iceland.{0,40}39\d,\d{3}"),
    ("table by year", "https://en.wikipedia.org/wiki/World_population", "world population in 1950", r"1950.{0,80}2[.,]\d"),
    ("price table", "https://developers.cloudflare.com/workers/platform/pricing/", "cost per additional million requests on the paid plan", r"\$0\.30 per additional million"),
    ("long spec", "https://www.rfc-editor.org/rfc/rfc9110.html", "is the PUT method idempotent", r"(?i)PUT.{0,80}idempotent|idempotent.{0,80}PUT"),
    ("statute", "https://www.law.cornell.edu/uscode/text/17/107", "factors to determine fair use effect upon potential market", r"effect of the use upon the potential market"),
    ("docs", "https://www.sqlite.org/limits.html", "maximum number of attached databases", r"125|SQLITE_MAX_ATTACHED"),
    ("pdf table 2", "https://arxiv.org/pdf/1810.04805", "BERT large F1 on SQuAD 1.1 test ensemble", r"93\.2"),
]
HOLDOUT = [  # written after tuning, never used to change the engine
    ("pdf 2-col table", "https://arxiv.org/pdf/1409.1556", "how many parameters in millions does network E have", r"144"),
    ("pdf prose", "https://arxiv.org/pdf/1412.6980", "good default settings for Adam step size", r"0\.001"),
    ("big table", "https://en.wikipedia.org/wiki/List_of_tallest_buildings", "height of Taipei 101 in metres", r"508"),
    ("element table", "https://en.wikipedia.org/wiki/List_of_chemical_elements", "melting point of tungsten", r"3[,.]?[46]\d\d"),
    ("long spec", "https://www.rfc-editor.org/rfc/rfc6749.html", "maximum lifetime recommended for authorization code", r"10 minutes"),
    ("statute", "https://www.law.cornell.edu/uscode/text/17/302", "how long does copyright last after the death of the author", r"70 years after"),
    ("docs", "https://nginx.org/en/docs/http/ngx_http_proxy_module.html", "default value of proxy_read_timeout", r"60s"),
    ("long article", "https://en.wikipedia.org/wiki/Great_Wall_of_China", "total length of all sections ever built", r"21,196"),
]
if "holdout" in sys.argv:
    CASES = HOLDOUT


async def main():
    f = Fetcher()
    async def one(c):
        t = time.monotonic()
        try: return await f.page(c[1]), time.monotonic() - t
        except Exception as e: return e, 0
    ok = 0
    for c, (p, took) in zip(CASES, await asyncio.gather(*map(one, CASES))):
        if isinstance(p, Exception): print("SKIP", c[0], repr(p)); continue
        t = time.monotonic(); o = outline(p, c[2], 40); rank = time.monotonic() - t
        got = [get_slice(p, x["slice_id"]) for x in o[:3]]
        hit = next((i for i, s in enumerate(got, 1) if re.search(c[3], s.content, re.S)), None)
        ok += hit == 1
        print(f"{'OK  ' if hit == 1 else 'MISS'} {c[0]:16} answer in slice #{hit}  full {tokens(p.raw):>7}  slice {got[0].tokens if got else 0:>4}  read {took:.1f}s rank {rank:.1f}s  {[w['code'] for w in p.warnings]}")
        if hit != 1 or "-v" in sys.argv:
            for x, s in zip(o, got): print("     ", x["title"][:170], "\n        ", s.content[:260].replace("\n", "\n         "))
    print(ok, "of", len(CASES), "with the answer in the first slice")
    await f.close()
if __name__ == "__main__":
    asyncio.run(main())
