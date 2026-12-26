"""Plays the engine as a plain agent does: python bench/agent.py [version|two|table|filing|claim] [-v]

For each question the agent makes one or more short keyword searches. For each it inspects the first three results with the same
words and opens only the first part of each. A question is solved when every fact stands in what was opened. The questions are our
own and none is one of the hackathon's practice tasks. Search replies are kept, so a rerun costs no credits.
"""
import asyncio, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine.search as search
from bench.sources import remember
from engine.fetch import Fetcher
from engine.library import release_dates
from engine.page import tokens
from engine.rank import get_slice, outline
from server import OUTLINE


def day(y, m, d):
    n = "January February March April May June July August September October November December".split()[m - 1]
    return rf"{y}-{m:02d}-{d:02d}|{n[:3]}\w*\.? 0?{d},? {y}|\b0?{d} {n[:3]}\w*,? {y}"


def newest(name, when, site):
    return [f"newest {name} first stable release as of {when} {site}", f"previous to newest {name} first stable release as of {when} {site}"]


TASKS = {
    "version": [
        (newest("PostgreSQL major version", "January 15 2025", "official postgresql.org announcement"), [day(2024, 9, 26), day(2023, 9, 14)]),
        (newest("PHP 8.x feature version", "January 31 2025", "official php.net announcement"), [day(2024, 11, 21), day(2023, 11, 23)]),
        (newest("Rust stable version", "March 1 2025", "official Rust blog"), [day(2025, 2, 20), day(2025, 1, 9)]),
        (newest("Kubernetes minor version", "February 1 2025", "official Kubernetes blog"), [day(2024, 12, 11), day(2024, 8, 13)]),
        (["Node.js latest LTS release line as of June 1, 2025 official release notes original release date", "Node.js previous to latest LTS release line as of June 1, 2025 official release notes original release date"], [day(2024, 4, 24), day(2023, 4, 18) + "|" + day(2023, 4, 17)]),
        (newest("OpenSSL 3.x minor series", "January 31 2025", "official OpenSSL release"), [day(2024, 10, 22), day(2024, 4, 9)]),
        (newest("Python 3.x feature series", "January 31 2025", "python.org"), [day(2024, 10, 7), day(2023, 10, 2)]),
    ],
    "two": [
        (["Sydney Opera House architect design", "biography birth year of the architect who designed the Sydney Opera House", "Sydney Harbour Bridge opening year bridge history"], ["Utzon", "1918", r"opened[^.]*1932|1932[^.]*open|Opened[^\n]*1932"]),
        (["Hubble Space Telescope NASA namesake origin of name", "birth year of the astronomer Hubble Space Telescope is named for biography", "James Webb Space Telescope NASA launch year mission history"], ["Edwin", "1889", "2021"]),
        (["Washington Monument original architect design", "biography birth year of the architect who designed the Washington Monument", "Lincoln Memorial dedication year National Park Service history"], ["Mills", "1781", "1922"]),
        (["strait between Alaska and Russia namesake", "explorer who gave his name to the strait between Alaska and Russia birth date", "Stanford University year founded history"], ["Bering", "1681", "1885"]),
        (["Centre Pompidou architect design", "Musée de l'Orangerie officially opened as museum year history"], ["Piano", "Rogers", "1927"]),
        (["Ferris wheel namesake engineer history", "biography birth year of the engineer the Ferris wheel is named for", "Tower Bridge London opening year bridge history"], ["George", "1859", "1894"]),
    ],
    "table": [
        (["1988 Seoul Summer Olympics overall medal table Hungary gold medals country row"], [r"Hungary[^\n]*\| 11 \| 6 \| 6"]),
        (["1996 Atlanta Summer Olympics overall medal table Cuba total medals country row"], [r"Cuba[^\n]*\| 9 \| 8 \| 8 \| 25"]),
        (["2014 Sochi Winter Olympics overall medal table Norway Canada silver bronze medals"], [r"Norway[^\n]*\| 11 \| [56] \| 10", r"Canada[^\n]*\| 10 \| 10 \| 5"]),
        (["2014 FIFA World Cup final standings all rounds Germany GF goals for"], [r"Germany[^\n]*\| 18 \| 4 \|"]),
        (["2010 FIFA World Cup final standings all rounds Spain GA goals against"], [r"Spain[^\n]*\| 8 \| 2 \|"]),
        (["2011 Canadian census population by province and territory Alberta absolute population change"], [r"Alberta[^\n]*3,645,257"]),
        (["2000 United States census state rankings Ohio population 2000 compared to preceding census"], [r"Ohio[^\n]*11,353,140"]),
    ],
    "filing": [
        (["Amazon FY2022 Form 10-K Consolidated Balance Sheets Property and equipment, net as of December 31, 2022"], ["186,715"]),
        (["Walmart Inc. fiscal 2023 Form 10-K Consolidated Balance Sheets total assets January 31 2023"], ["243,197"]),
        (["NIKE, Inc. FY2022 Form 10-K Consolidated Balance Sheets Inventories Total current assets May 31 2022"], ["8,420", "28,213"]),
        (["Coca-Cola Company 2021 annual report Consolidated Balance Sheet Goodwill December 31 2021 millions"], ["19,363"]),
        (["Target Corporation FY2022 Form 10-K Consolidated Statements of Financial Position Inventory January 28 2023"], ["13,499"]),
        (["Caterpillar 2022 annual report Consolidated Statement of Financial Position total assets December 31 2022"], ["81,943"]),
        (["The Walt Disney Company FY2022 Form 10-K Consolidated Balance Sheets total assets October 1 2022"], ["203,631"]),
        (["Home Depot fiscal 2021 annual report Consolidated Balance Sheet asset Merchandise inventories January 30 2022"], ["22,068"]),
    ],
    "claim": [
        (["Mapp v. Ohio, 367 U.S. 643 (1961) majority opinion evidence obtained by unconstitutional search state court holding"], [r"inadmissible in a\s+state court"]),
        (["Loving v. Virginia, 388 U.S. 1 (1967) majority opinion freedom to marry person of another race holding"], [r"cannot be infringed by the\s+State|deprive all the State.s citizens of liberty"]),
        (["Tinker v. Des Moines, 393 U.S. 503 (1969) majority opinion students teachers freedom of speech at school"], [r"shed their\s+constitutional rights"]),
        (["Katz v. United States 389 U.S. 347 (1967) majority opinion what the Fourth Amendment protects"], [r"protects\s+people, not\s+places"]),
        (["New York Times Co. v. Sullivan, 376 U.S. 254 (1964) majority opinion public official damages defamatory falsehood proof required"], [r"actual\s+malice"]),
        (["Marbury v. Madison 5 U.S. 137 (1803) opinion who decides what the law is"], [r"emphatically\s+the\s+province"]),
    ],
}


async def main(kinds, verbose):
    search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    f, room = Fetcher(), asyncio.Semaphore(3)

    async def ask(q, log):
        size, opened, t = 0, [], time.monotonic()
        try:
            found = await asyncio.wait_for(search.find(f, q), 20)
        except Exception as e:
            log.append(f"    find {e!r} | {q}")
            return 0, [], 20
        took = time.monotonic() - t
        size += tokens(json.dumps(found))
        log.append(f"    {took:.0f}s {q[:120]}")
        for r in found[:3]:
            try:
                p = await asyncio.wait_for(f.page(r["url"]), 25)
                o = await asyncio.to_thread(outline, p, q, OUTLINE, await release_dates(f.client, q))
                text = get_slice(p, o[0]["slice_id"]).content
                size += tokens(json.dumps(o)) + tokens(text)
                opened.append(text)
                log.append(f"        {r['url'][8:85]} > " + re.sub(r"\s+", " ", text)[-230:])
            except Exception as e:
                log.append(f"        {r['url'][8:85]} ERR {str(e)[:50]}")
        return size, opened, took

    async def play(asks, facts):
        async with room:
            log = []
            got = await asyncio.gather(*(ask(q, log if len(asks) == 1 else log) for q in asks))
            text = [t for _, ts, _ in got for t in ts]
            missing = [x for x in facts if not any(re.search(x, t) for t in text)]
            return missing, sum(s for s, _, _ in got), max(x[2] for x in got), log
    for kind in kinds:
        out = await asyncio.gather(*(play(*t) for t in TASKS[kind]))
        for (asks, _), (missing, size, took, log) in zip(TASKS[kind], out):
            if verbose:
                print(("SOLVED" if not missing else "MISSED"), size, asks[0][:80], "" if not missing else f"no {[m[:22] for m in missing]}")
                print("\n".join(log) if missing or "-a" in sys.argv else "", end="\n" if missing else "")
        print(f"{kind:8} solved {sum(not x[0] for x in out)} of {len(out)}  typical total reply {sorted(x[1] for x in out)[len(out) // 2]} tokens  slowest find {max(x[2] for x in out):.0f}s", flush=True)
    await f.close()

if __name__ == "__main__":
    asyncio.run(main([k for k in TASKS if k in sys.argv] or list(TASKS), "-v" in sys.argv))
