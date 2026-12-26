"""Four kinds of question that need the right source: python bench/kinds.py [filing|table|version|two] [-v]

The questions are our own and none is one of the hackathon's practice tasks. Each is played the way an agent would: find with the
whole question, inspect the first results, open the best parts. Search replies are kept, so a rerun costs no credits.
Prints how often every fact was in the first part of the first page, in its top three parts, and in the top three pages.
"""
import asyncio, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine.search as search
from bench.sources import remember
from engine.page import tokens
from engine.fetch import Fetcher
from engine.rank import get_slice, outline
from server import OUTLINE

SEC, WIKI = r"sec\.gov", r"en\.wikipedia\.org"
KINDS = {
    "filing": [  # question, facts, address of a source that counts
        ("From the Consolidated Balance Sheets in Amazon.com's FY2022 Form 10-K, what was property and equipment, net as of December 31, 2022? Answer in millions of dollars.", ["186,715"], SEC),
        ("Per Walmart Inc.'s fiscal 2023 Form 10-K Consolidated Balance Sheets, what were total assets as of January 31, 2023? Answer in millions.", ["243,197"], SEC),
        ("From the Consolidated Balance Sheets in NIKE, Inc.'s FY2022 Form 10-K, give Inventories and Total current assets as of May 31, 2022 (in millions of dollars).", ["8,420", "28,213"], SEC),
        ("In The Coca-Cola Company's 2021 Form 10-K balance sheet, what was the carrying amount of goodwill at December 31, 2021?", ["19,363"], SEC),
        ("Per The Walt Disney Company FY2022 Form 10-K, what were total assets as of October 1, 2022? In millions.", ["203,631"], SEC),
        ("From The Home Depot's fiscal 2021 Form 10-K, what were merchandise inventories as of January 30, 2022?", ["22,068"], SEC),
        ("From Target Corporation's 2022 Form 10-K Consolidated Statements of Financial Position, give Inventory as of January 28, 2023.", ["13,499"], SEC),
        ("Per Caterpillar Inc.'s 2022 Form 10-K, what were total assets at December 31, 2022, in millions of dollars?", ["81,943"], SEC),
    ],
    "table": [
        ("In the Rio 2016 Summer Olympics overall medal table, how many gold medals are listed for Kenya? Use the country row.", [r"Kenya[^\n]*\| 6 \|"], WIKI),
        ("In the Atlanta 1996 Summer Olympics overall medal table, what is Cuba's total number of medals? Use the overall country row.", [r"Cuba[^\n]*\| 25 \|"], WIKI),
        ("In the 2014 FIFA World Cup final standings table, what number is in Germany's Goals For (GF) column? Use the full tournament.", [r"Germany[^\n]*\| 18 \|"], WIKI),
        ("In the 2010 FIFA World Cup final standings table, what number is in Spain's Goals Against (GA) column? Use the full tournament, not only the group stage.", [r"Spain[^\n]*\| 8 \| 2 \|"], WIKI),
        ("In the 2011 Canadian census table for population by province and territory, what was Alberta's population?", [r"Alberta[^\n]*3,645,257"], WIKI),
        ("Use the state rankings table in the 2000 United States census. What resident population does it give for Ohio at the 2000 census?", [r"Ohio[^\n]*11,353,140"], WIKI),
        ("Using the overall Sochi 2014 Winter Olympics medal table, give the silver and bronze medal counts for Norway and for Canada.", [r"Norway[^\n]*\| 6 \| 10 \|", r"Canada[^\n]*\| 10 \|"], WIKI),
        ("How many Test centuries are listed for Rahul Dravid in the table of players with the most Test hundreds?", [r"Dravid[^\n]*36"], r"."),
    ],
    "version": [
        ("As of January 15, 2025, when did the two newest PostgreSQL major versions first have a stable release? Give both dates, newest first, and cite the official announcements.", [r"2024-09-26|September 26, 2024|26(?:th)? September 2024", r"2023-09-14|September 14, 2023|14(?:th)? September 2023"], r"postgresql\.org"),
        ("As of February 1, 2025, on what dates did the two newest Kubernetes minor versions first ship? Cite the official Kubernetes release announcements.", [r"December 11, 2024|2024-12-11", r"August 13, 2024|2024-08-13"], r"kubernetes\.(?:io|dev)"),
        ("As of January 31, 2025, when were the two newest PHP 8.x feature versions first released? Cite the official php.net announcements.", [r"21 Nov(?:ember)? 2024|2024-11-21|November 21, 2024", r"23 Nov(?:ember)? 2023|2023-11-23|November 23, 2023"], r"php\.net"),
        ("As of January 31, 2025, when were the final releases of the two newest Python 3 feature versions? Cite python.org.", [r"2024-10-07|Oct(?:ober|\.)? 0?7, 2024|7 October 2024", r"2023-10-02|Oct(?:ober|\.)? 0?2, 2023|2 October 2023"], r"python\.org"),
        ("As of March 1, 2025, on what dates did the two newest Rust stable releases ship? Cite the official Rust blog.", [r"2025-02-20|Feb(?:ruary|\.)? 20, 2025", r"2025-01-09|Jan(?:uary|\.)? 0?9, 2025"], r"rust-lang\.org"),
        ("As of June 1, 2025, when were the two newest Node.js LTS release lines first released? Cite nodejs.org.", [r"2024-04-24|April 24, 2024|24 April 2024", r"2023-04-18|April 18, 2023|18 April 2023|2023-04-17"], r"nodejs\.org"),
        ("As of June 1, 2024, on what dates were the two newest Angular major versions first released? Cite the official Angular site or blog.", [r"May 22, 2024|2024-05-22|22 May 2024", r"November 8, 2023|2023-11-08|Nov(?:ember)? 0?8, 2023|8 November 2023"], r"angular\.(?:dev|io)"),
    ],
    "two": [
        ("Who designed the Sydney Opera House? Give the architect's birth year, the year the Sydney Harbour Bridge opened, and the difference between those years.", [r"Utzon", r"1918", r"1932"], WIKI),
        ("Which astronomer is the Hubble Space Telescope named for? Give the astronomer's birth year and the launch year of the James Webb Space Telescope.", [r"1889", r"2021"], WIKI),
        ("Who was the Washington Monument's original architect? Give his birth year and the year the Lincoln Memorial was dedicated.", [r"Mills", r"1781", r"1922"], WIKI),
        ("How old was the University of Oxford's Bodleian Library, opened in 1602, when Isaac Newton was born? Give his birth year.", [r"1602", r"164[23]"], WIKI),
    ],
}


async def main(kinds, verbose):
    search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    f, room = Fetcher(), asyncio.Semaphore(3)

    async def one(q, facts, home):
        async with room:
            t = time.monotonic()
            try:
                found = await asyncio.wait_for(search.find(f, q), 20)
            except Exception as e:
                return q, time.monotonic() - t, repr(e), [], 0, 0, 0, 0
            took, rows, parts, size = time.monotonic() - t, [], [], tokens(json.dumps(found))
            for r in found[:3]:
                try:
                    p = await asyncio.wait_for(f.page(r["url"]), 30)
                    o = await asyncio.to_thread(outline, p, q, OUTLINE)
                    parts.append([get_slice(p, x["slice_id"]).content for x in o[:3]])
                    size += (tokens(json.dumps(o)) + tokens(parts[-1][0])) * (len(rows) == 0)
                    rows.append(f"{r['url'][:100]} | {o[0]['title'][:90] if o else 'empty'}")
                except Exception as e:
                    parts.append([]); rows.append(f"{r['url'][:100]} | {str(e)[:60]}")
            has = lambda texts: all(any(re.search(x, t) for t in texts) for x in facts)
            own = bool(found) and bool(re.search(home, found[0]["url"]))
            return q, took, rows, own, has((parts or [[]])[0][:1]), has((parts or [[]])[0]), has([t for ps in parts for t in ps]), size
    for kind in kinds:
        out = await asyncio.gather(*(one(*c) for c in KINDS[kind]))
        n = len(out)
        for q, took, rows, own, a, b, c, _ in out:
            if verbose:
                print(f"{'source ' if own else '-      '}{'first ' if a else 'top3  ' if b else 'pages ' if c else 'MISS  '} {took:4.1f}s {q[:110]}")
                print("        " + "\n        ".join(rows if isinstance(rows, list) else [rows]))
        print(f"{kind:8} right source first {sum(bool(x[3]) for x in out)}/{n}  facts in first part {sum(bool(x[4]) for x in out)}/{n}  in its top three {sum(bool(x[5]) for x in out)}/{n}  in the top three pages {sum(bool(x[6]) for x in out)}/{n}  slowest find {max(x[1] for x in out):.0f}s  typical reply size {sorted(x[7] for x in out)[n // 2]} tokens", flush=True)
    await f.close()

if __name__ == "__main__":
    asyncio.run(main([k for k in KINDS if k in sys.argv] or list(KINDS), "-v" in sys.argv))
