"""Real long pages: does the best slice hold the answer, and how much smaller is it?
Cost counts the whole inspect reply plus the opened slice. Usage: python bench/measure.py [port]"""
import concurrent.futures as cf, json, re, sys, urllib.request
import httpx
from bs4 import BeautifulSoup
P = sys.argv[1] if len(sys.argv) > 1 else "8787"
CASES = [
    ("https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api", "requests per hour for unauthenticated users", r"\b60 requests per hour"),
    ("https://developers.cloudflare.com/workers/platform/limits/", "memory limit per isolate", r"128 ?MB"),
    ("https://developers.cloudflare.com/workers/platform/pricing/", "minimum monthly charge paid plan", r"\$5"),
    ("https://www.rfc-editor.org/rfc/rfc9110.html", "what does status code 418 mean", r"418"),
    ("https://en.wikipedia.org/wiki/Mount_Everest", "first confirmed ascent Hillary Norgay date", r"1953"),
    ("https://docs.python.org/3/library/asyncio-task.html", "limit how long to wait for an awaitable with timeout", r"asyncio\.timeout|wait_for"),
    ("https://www.postgresql.org/docs/current/runtime-config-resource.html", "default value of shared_buffers", r"128 megabytes"),
    ("https://www.sqlite.org/limits.html", "maximum number of attached databases", r"125"),
]
# Never used while tuning.
HOLDOUT = [
    ("https://nginx.org/en/docs/http/ngx_http_core_module.html", "client_max_body_size default", r"client_max_body_size 1m"),
    ("https://redis.io/docs/latest/commands/set/", "option to only set the key if it does not already exist", r"\bNX\b"),
    ("https://docs.python.org/3/library/sqlite3.html", "how to enable autocommit attribute default", r"LEGACY_TRANSACTION_CONTROL"),
    ("https://en.wikipedia.org/wiki/Great_Barrier_Reef", "how long is the reef in kilometres", r"2,300"),
    ("https://git-scm.com/docs/git-rebase", "autosquash fixup commits", r"fixup!"),
    ("https://www.gov.uk/guidance/immigration-rules/immigration-rules-appendix-visitor", "how long can a standard visitor stay", r"6 months"),
]
if "holdout" in sys.argv:
    CASES = HOLDOUT
def call(path, **b):
    r = urllib.request.Request(f"http://127.0.0.1:{P}{path}", json.dumps({"contract": "agent-search/1", **b}).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=60))
tok = lambda s: (len(s) + 3) // 4
def one(c):
    url, q, want = c
    try:
        html = httpx.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, follow_redirects=True).text
        soup = BeautifulSoup(html, "lxml")
        [t.decompose() for t in soup(["script", "style"])]
        full = re.sub(r"\s+", " ", soup.get_text(" "))
        o = call("/inspect", url=url, query=q)
        cost, rank = tok(json.dumps(o)), None
        for i, s in enumerate(o["outline"][:3], 1):
            r = call("/open", url=url, slice_id=s["slice_id"]); cost += tok(json.dumps(r))
            if re.search(want, r["content"]):
                rank = i; break
        return url, tok(full), cost, 100 * (1 - cost / tok(full)), rank, bool(re.search(want, full)), [w["code"] for w in o["warnings"]]
    except Exception as e:
        return url, repr(e)[:150]
with cf.ThreadPoolExecutor(8) as ex:
    for r in ex.map(one, CASES):
        print(r if len(r) == 2 else "%-62s full %6d  used %5d  saved %5.1f%%  found in slice #%s  (in page: %s) %s" % (r[0][8:70], *r[1:]))
