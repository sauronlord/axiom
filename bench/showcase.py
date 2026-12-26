"""Saves a real run for the demo page: python bench/showcase.py  ->  web/run.json

Runs every example in web/examples.json through the engine, checks each answer against the source fetched
separately, records real /find, /inspect and /open replies, and re-runs the accuracy sets. It stops without
writing anything if an answer is missing from its source.
"""
import concurrent.futures as cf, datetime as dt, io, json, os, re, statistics, subprocess, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

AGENT = {"user-agent": "Mozilla/5.0"}
flat = lambda t: re.sub(r"\W+", "", t).lower()


def source(url):
    """The page as a plain reader sees it, without the engine."""
    r = httpx.get(url, headers=AGENT, timeout=30, follow_redirects=True)
    if r.content[:5] == b"%PDF-":
        return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    soup = BeautifulSoup(r.text, "lxml")
    [t.decompose() for t in soup(["script", "style"])]
    return re.sub(r"\s+", " ", soup.get_text(" "))


def around(text, mark, before=130, after=170):
    i = text.index(mark)
    return text[max(0, i - before):i + after].strip()


def row(result):
    """A table row with its headings."""
    lines = [l for l in result["slice"]["content"].split("\n") if l.startswith("|")]
    return f"{lines[0]}\n{lines[-1]}"


def score(*args):
    """The last 'N of M' a benchmark prints."""
    out = subprocess.run([sys.executable, *args], cwd=HERE, capture_output=True, text=True, timeout=170).stdout
    return [int(n) for n in re.findall(r"(\d+) of (\d+)", out.strip().splitlines()[-1])[0]]


def main():
    from fastapi.testclient import TestClient
    from server import app, load_env
    load_env()
    examples = json.load(open(os.path.join(HERE, "web", "examples.json")))
    with TestClient(app) as c, cf.ThreadPoolExecutor(8) as pool:
        def post(path, **b):
            d = c.post(path, json=b).json()
            if d.get("error"):
                raise SystemExit(f"{path} {b}: {d['error']}")
            return d
        api = lambda path, **b: post(path, contract="agent-search/1", **b)
        scores = {k: pool.submit(score, *a) for k, a in {"formats": ("bench/probe.py", "holdout"), "names": ("bench/names.py", "third"), "sources": ("bench/sources.py", "holdout")}.items()}
        raw = dict(zip([e["url"] for e in examples], pool.map(source, [e["url"] for e in examples])))

        results = []
        for e in examples:
            d = post("/demo/compare", url=e["url"], query=e["question"])
            line, text = d["slice"]["line"], flat(raw[e["url"]])
            cells = [x for x in line.strip("| ").split("|") if re.search(r"\d|\w{4}", x)] if d["slice"]["kind"] == "table" else [line]
            bad = [x for x in cells if flat(x) not in text]
            if e["must"] not in line or bad:
                raise SystemExit(f"NOT CONFIRMED {e['question']}: {line!r} not in source: {bad}")
            keep = {k: d[k] for k in ("title", "url", "date", "full_tokens", "slice", "slice_tokens", "outline_tokens")}
            results.append({"question": e["question"], "group": e["group"], "icon": e["icon"], "pdf": d["parts"][0]["title"].startswith("Page "), **keep})
            print("confirmed", e["question"], "|", line[:90])

        ask = examples[4]
        find = {"query": "Cloudflare Workers paid plan", "role": "finance", "freshness": None}
        inspect = {"url": ask["url"], "query": ask["question"]}
        found, outline = api("/find", **find), api("/inspect", **inspect)
        open_ = {"url": ask["url"], "slice_id": outline["outline"][0]["slice_id"]}
        samples = [{"path": "/find", "request": find, "reply": {**found, "results": found["results"][:2]}, "of": len(found["results"]), "shown": 2, "what": "results"},
                   {"path": "/inspect", "request": inspect, "reply": {**outline, "outline": outline["outline"][:3]}, "of": len(outline["outline"]), "shown": 3, "what": "parts"},
                   {"path": "/open", "request": open_, "reply": api("/open", **open_)}]

        paper, people = raw[examples[0]["url"]], raw[examples[2]["url"]]
        quotes, old, supa = "https://quotes.toscrape.com/js/", "https://datatracker.ietf.org/doc/html/rfc2616", examples[5]["url"]
        q = post("/demo/compare", url=quotes, query="quote about the world as we have created it")
        o = post("/demo/compare", url=old, query="maximum age of a response")
        s = post("/demo/compare", url=supa, query=examples[5]["question"])
        hidden = BeautifulSoup(httpx.get(supa, headers=AGENT, timeout=30, follow_redirects=True).text, "lxml").find(string=re.compile("For AI agents")).parent
        warn = lambda d, code: next(w["detail"] for w in d["warnings"] if w["code"] == code)
        assert "The world as we have created it" in q["slice"]["line"] and "The world as we have" not in source(quotes)
        assert "For AI agents" not in s["full"]
        handles = [
            {"name": "PDF tables", "text": "Rows and columns are rebuilt from the positions of the letters on the page.", "url": examples[0]["url"], "before": around(paper, "19.38 4.49", 150, 60), "after": row(results[0])},
            {"name": "Very large tables", "text": "One row comes back with its headings, so a number never loses its meaning.", "url": examples[2]["url"], "before": around(people, results[2]["slice"]["line"].split("|")[2].strip()), "after": row(results[2])},
            {"name": "JavaScript pages", "text": "If a page arrives almost empty, it is opened in a real browser first.", "url": quotes, "before": source(quotes), "after": q["slice"]["line"]},
            {"name": "Outdated pages", "text": "When a page says it has been replaced, the agent is told, and pointed to the new one.", "url": old, "before": around(o["full"], "Hypertext Transfer Protocol", 14, 150), "after": warn(o, "outdated")},
            {"name": "Text aimed at AI", "text": "Orders to an AI and notes hidden from people are taken out before anything is ranked. This real one was harmless.", "url": supa, "before": re.sub(r"\s+", " ", hidden.get_text(" ")).strip(), "after": warn(s, "injection")},
        ]
        done = {k: f.result() for k, f in scores.items()}
    saved = [100 * (1 - (r["slice_tokens"] + r["outline_tokens"]) / r["full_tokens"]) for r in results]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True).stdout.strip()
    out = {"date": str(dt.date.today()), "commit": commit, "results": results, "samples": samples, "handles": handles, "scores": done, "median_saved": round(statistics.median(saved))}
    json.dump(out, open(os.path.join(HERE, "web", "run.json"), "w"), ensure_ascii=False, indent=1)
    print("scores", done, "median saved", out["median_saved"])


if __name__ == "__main__":  # the engine starts helper processes, which import this file again
    main()
