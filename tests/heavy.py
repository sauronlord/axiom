"""Sends a running server large pages and many questions at once: python tests/heavy.py http://127.0.0.1:8787 [rounds]"""
import json, sys, time, urllib.error, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

BASE, ROUNDS = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2
PAGES = ["https://www.gutenberg.org/files/2600/2600-h/2600-h.htm", "https://html.spec.whatwg.org/", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
         "https://arxiv.org/pdf/2303.08774", "https://arxiv.org/pdf/2005.14165", "https://arxiv.org/pdf/2307.09288", "https://en.wikipedia.org/wiki/World_War_II",
         "https://www.gutenberg.org/files/1342/1342-h/1342-h.htm", "https://www.rfc-editor.org/rfc/rfc9110.html", "https://en.wikipedia.org/wiki/List_of_countries_by_population_(United_Nations)"]
ASKED = ["What is the capital of Australia?", "How tall is the Eiffel Tower?", "Who wrote War and Peace?"]


def call(path, body):
    began = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, json.dumps(body).encode(), {"content-type": "application/json"}), timeout=70) as r:
            said, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        said, text = e.code, e.read().decode()
    return path, said, round(time.monotonic() - began, 1), json.loads(text.strip().split("\n")[-1]).get("error", {}).get("message", "")[:60]


for n in range(ROUNDS):
    jobs = [("/inspect", {"contract": "agent-search/1", "url": u, "query": "results in the table"}) for u in PAGES] + [("/demo/ask", {"query": q}) for q in ASKED]
    with ThreadPoolExecutor(3 if n % 2 else 8) as pool:  # a crowd first, then a pace at which every page is really read
        out = list(pool.map(lambda j: call(*j), jobs))
    for (what, _), k in sorted(Counter(((p, s, m), 0) for p, s, _, m in out).items()):
        print(k, *what)
    print("slowest", max(t for _, _, t, _ in out), "s")
    assert all(s in (200, 502, 503) or m for _, s, _, m in out), out
time.sleep(3)
_, said, seconds, why = call("/inspect", {"contract": "agent-search/1", "url": "https://example.com/", "query": "what is this domain for"})
assert said == 200, (said, why)
print("Still answers afterwards, in", seconds, "s")
