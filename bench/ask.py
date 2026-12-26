"""Everyday questions with no link: python bench/ask.py [tune|test|fresh] [-v] [--new]

The answers were written down before the engine saw the questions. None come from the hackathon's tasks.
`test` was run once before any change was made because of it. A question with no answer passes only if the
engine says so. Search replies are kept in a temp folder, so a rerun costs no search credits; --new asks again.
"""
import asyncio, json, os, re, shutil, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine.search as search
from bench.sources import KEEP, remember
from engine.answer import ask
from engine.fetch import Fetcher

SETS = {"tune": [
    ("How tall is Mount Everest?", r"8,?84[89]"), ("Who wrote The God of Small Things?", r"Arundhati Roy"), ("What is the boiling point of ethanol?", r"78"),
    ("When did India become a republic?", r"(26(th)? January|January 26(th)?),? ?(of )?1950|1950"), ("What is the capital of Australia?", r"Canberra"),
    ("How much does GitHub Copilot Pro cost per month?", r"\$ ?10"), ("What is the GST rate on gold jewellery in India?", r"\b3 ?%"), ("What is the default port for PostgreSQL?", r"5432"),
    ("How many bones are in the adult human body?", r"206"), ("What is the current RBI repo rate?", r"[4-6](\.\d+)? ?(%|per cent)"),
    ("Who won the 2031 Cricket World Cup?", None), ("What is the population of the village of Quellmoor-Zandt?", None)],
"test": [
    ("How deep is the Mariana Trench?", r"10[,.]?9\d|11[,.]0\d|36,?0\d\d|35,?8\d\d"), ("Who invented the World Wide Web?", r"Berners-Lee"), ("What year did the Titanic sink?", r"1912"),
    ("How far is the Moon from Earth?", r"38[45],?\d|238,\d|239,\d"), ("What is the speed of light in metres per second?", r"299[, ]?792[, ]?458|3 ?[x×] ?10"),
    ("How long should I boil an egg for a soft yolk?", r"\b(4|5|6|7|four|five|six|seven)\b.*min"),
    ("How much does Spotify Premium Individual cost per month in India?", r"(₹|Rs\.? ?|INR ?)139"), ("How much does a US passport book cost for an adult?", r"\$ ?(130|165)"),
    ("What is the price of the Notion Plus plan per user?", r"\$ ?(8|10|12)"), ("What is the minimum age to vote in India?", r"^(?!After studying).{0,400}\b18\b"),
    ("How much liquid can I carry in hand luggage on a plane?", r"100 ?ml|100 mill?i?|3\.4"), ("What is the fee for filing an RTI application in India?", r"(₹|Rs\.? ?|rupees )\s?10|10/?-|10 rupees|ten"),
    ("How long is an Indian passport valid for adults?", r"\b(10|ten) years"), ("What is the current PPF interest rate?", r"7\.1"),
    ("How do I undo the last git commit but keep my changes?", r"reset|--soft"), ("What HTTP status code means too many requests?", r"429"),
    ("What is the default value of innodb_buffer_pool_size in MySQL?", r"(?<!chunk_size is )(134,?217,?728|128 ?M)"), ("How many requests per hour can I make to the GitHub API without authentication?", r"\b60\b"),
    ("Who was the first woman president of India?", r"Pratibha"), ("Which is the longest river in India?", r"Gang(a|es)"),
    ("When is Diwali in 2027?", r"(29|28|30)(th)? Oct|Oct(ober)? (29|28|30)"), ("How many Lok Sabha seats does Uttar Pradesh have?", r"\b80\b"),
    ("Who won the 2035 FIFA World Cup?", None), ("What is the phone number of the Blorvex Dynamics office in Pune?", None), ("How many employees does Quibbletronix Ltd have?", None)],
"fresh": [
    ("How many teeth does an adult human have?", r"\b32\b"), ("Who painted The Starry Night?", r"Van Gogh"), ("What is the melting point of iron?", r"1[, ]?53[58]|2[, ]?800"),
    ("When was the Reserve Bank of India established?", r"1935"), ("What is the height of the Statue of Unity?", r"182"), ("How long is a UK driving licence photocard valid?", r"\b(10|ten) years"),
    ("What is the maximum file size for a Gmail attachment?", r"25 ?MB"), ("What is the default port for Redis?", r"6379"), ("How much maternity leave are women entitled to in India?", r"26 weeks|twenty-six weeks"),
    ("Who is the author of Clean Code?", r"Robert C|Martin"), ("What is the entry fee for the Moon Palace Museum in Nashik?", None), ("When did the Frobnitz Bridge in Kochi open?", None)]}


async def main(name, verbose, new):
    if new:
        shutil.rmtree(KEEP, ignore_errors=True)
    search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    fetcher, gate, rows = Fetcher(), asyncio.Semaphore(4), []

    async def one(query, want):
        async with gate:
            t = time.monotonic()
            best, sources, count = await ask(fetcher, query, lambda *a: None)
            took = time.monotonic() - t
        line = best["line"] if best else ""
        ok = bool(best and re.search(want, line, re.I)) if want else best is None
        rows.append((ok, took, count))
        print("ok  " if ok else "MISS", f"{took:4.1f}s", query, "|", line[:170] or "(no reliable answer)", "|", best and best["host"], f"{best['lines'][0]['cover']:.2f}" if best else "", " ".join(s["verdict"] for s in sources), flush=True)
        if verbose and not ok:
            for s in sources:
                for c in s["lines"][:2]:
                    print(f"       {c['score']:.2f} cover {c['cover']:.2f} backed {c['backed']} {s['host']} | {c['line'][:150]}")
    await asyncio.gather(*(one(*c) for c in SETS[name]))
    await fetcher.close()
    times = sorted(r[1] for r in rows)
    print(f"typical {statistics.median(times):.1f}s, slowest {times[-1]:.1f}s (four at a time)")
    print(f"{name}: {sum(r[0] for r in rows)} of {len(rows)}")


if __name__ == "__main__":  # the engine starts helper processes, which import this file again
    asyncio.run(main(next((a for a in sys.argv[1:] if a in SETS), "tune"), "-v" in sys.argv, "--new" in sys.argv))
