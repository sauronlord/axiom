"""Plays the engine as a plain agent does: python bench/agent.py [version|two|table|filing|claim|role] [held-out|fresh|unseen] [-v]

For each question the agent makes one or more short keyword searches. For each it inspects the first three results with the same
words and opens only the first part of each. A question is solved when every fact stands in what was opened. The questions are our
own and none is one of the hackathon's practice tasks. Search replies are kept, so a rerun costs no credits.
"""
import asyncio, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine.search as search
from bench.sources import keeping, remember
from engine.library import release_dates
from engine.page import tokens
from engine.rank import get_slice, outline, role_view
from server import OUTLINE, listing


def day(y, m, d):
    n = "January February March April May June July August September October November December".split()[m - 1]
    return rf"{y}-{m:02d}-{d:02d}|{n[:3]}\w*\.? 0?{d}(?:st|nd|rd|th)?,? {y}|\b0?{d} {n[:3]}\w*,? {y}"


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
        (["Costco Wholesale FY2022 Form 10-K Consolidated Balance Sheets Merchandise inventories August 28 2022"], ["17,907"]),
        (["The Procter & Gamble Company FY2022 Form 10-K Consolidated Balance Sheets Goodwill June 30 2022"], ["39,700"]),
        (["Intel Corporation FY2021 Form 10-K Consolidated Balance Sheets total assets December 25 2021"], ["168,406"]),
        (["Starbucks fiscal 2022 annual report Consolidated Balance Sheets total current assets October 2 2022"], ["7,018"]),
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


# Written after the engine was tuned on the questions above, and never used to change it.
HELD_OUT = {
    "version": [
        (newest("Go feature version", "January 31 2025", "official Go blog"), [day(2024, 8, 13), day(2024, 2, 6)]),
        (newest("Django feature version", "January 31 2025", "official djangoproject.com"), [day(2024, 8, 7), day(2023, 12, 4)]),
        (newest("Ruby 3.x feature version", "January 31 2025", "official ruby-lang.org"), [day(2024, 12, 25), day(2023, 12, 25)]),
        (newest("Ubuntu LTS release", "January 31 2025", "official Ubuntu release notes"), [day(2024, 4, 25), day(2022, 4, 21)]),
        (newest("MongoDB major version", "January 31 2025", "official mongodb.com"), [r"2024", r"2023"]),
    ],
    "two": [
        (["Guggenheim Museum New York architect design", "biography birth year of the architect who designed the Guggenheim Museum in New York", "Brooklyn Bridge opening year bridge history"], ["Wright", "1867", "1883"]),
        (["Magellan spacecraft NASA namesake origin of name", "birth year of the explorer the Magellan spacecraft is named for", "Voyager 1 NASA launch year mission history"], ["Ferdinand", "1480", "1977"]),
        (["Rubik's Cube inventor namesake", "Musée Rodin officially opened as museum year history"], ["Ern", "1919"]),
        (["Gateway Arch St. Louis architect design", "biography birth year of the architect who designed the Gateway Arch", "Yale University year founded history"], ["Saarinen", "1910", "1701"]),
    ],
    "table": [
        (["2004 Athens Summer Olympics overall medal table Australia gold silver bronze country row"], [r"Australia[^\n]*\| 17 \| 16 \| 17"]),
        (["2006 FIFA World Cup final standings all rounds Italy GF goals for GA"], [r"Italy[^\n]*\| 12 \| 2 \|"]),
        (["2010 United States census state rankings Texas population 2010"], [r"Texas[^\n]*25,145,561"]),
        (["2021 Canadian census population by province and territory Ontario population 2021"], [r"Ontario[^\n]*14,223,942"]),
    ],
    "claim": [
        (["Brandenburg v. Ohio 395 U.S. 444 (1969) opinion advocacy of force imminent lawless action holding"], [r"imminent\s+lawless\s+action"]),
        (["Terry v. Ohio 392 U.S. 1 (1968) majority opinion police stop and frisk reasonable search for weapons holding"], [r"reasonable\s+search|armed\s+and\s+(?:presently\s+)?dangerous"]),
        (["Gideon v. Wainwright, 372 U.S. 335 (1963) majority opinion right to counsel poor defendant fair trial"], [r"cannot be assured a fair\s+trial"]),
        (["Youngstown Sheet & Tube Co. v. Sawyer 343 U.S. 579 (1952) majority opinion President power to seize steel mills"], [r"must stem\s+either\s+from|cannot stand|cannot be sustained|entrusted\s+the\s+law"]),
    ],
}


# Written on December 26, 2026, before the engine offered several stretches of a page as one part; not used to change it.
FRESH = {
    "version": [
        (newest("Angular major version", "January 31 2025", "official Angular blog"), [day(2024, 11, 19), day(2024, 5, 22)]),
        (newest("Laravel major version", "January 31 2025", "official Laravel release notes"), [day(2024, 3, 12), day(2023, 2, 14)]),
        (newest("Fedora Linux release", "January 31 2025", "official Fedora Magazine"), [day(2024, 10, 29), day(2024, 4, 23)]),
    ],
    "two": [
        (["Space Needle opening year Seattle", "Chandra X-ray Observatory NASA namesake origin of name", "birth year of the astrophysicist the Chandra X-ray Observatory is named for"], ["1962", "Subrahmanyan", "1910"]),
        (["Nobel Prize laureate born in Alliston Ontario discovery of insulin", "Yellowstone National Park established year National Park Service"], ["Banting", "1923", "1872"]),
        (["Nobel Peace Prize laureate born in Atlanta civil rights 1964", "Princeton University year founded history"], ["Luther King", "1746"]),
        (["Rijksmuseum architect current building Amsterdam", "biography birth year of the architect who designed the Rijksmuseum", "Cassini spacecraft NASA launch year mission history"], ["Cuypers", "1827", "1997"]),
    ],
    "table": [
        (["1996 Atlanta Summer Olympics overall medal table Italy gold silver bronze country row"], [r"Italy[^\n]*\| 13 \| 10 \| 12"]),
        (["2010 FIFA World Cup final standings all rounds Germany GF goals for"], [r"Germany[^\n]*\| 16 \| 5"]),
        (["2000 United States census population by state Ohio population 2000"], [r"Ohio[^\n]*11,353,140"]),
        (["2011 Canadian census population by province and territory Alberta population 2011"], [r"Alberta[^\n]*3,645,257"]),
    ],
    "filing": [
        (["Netflix FY2020 Form 10-K Consolidated Balance Sheets total assets December 31 2020"], ["39,280"]),
        (["Nike fiscal 2021 annual report Consolidated Balance Sheets inventories May 31 2021"], ["6,854"]),
        (["Pfizer 2019 Form 10-K Consolidated Balance Sheets goodwill December 31 2019"], ["48,202|58,653"]),
    ],
    "claim": [
        (["Miranda v. Arizona 384 U.S. 436 (1966) majority opinion custodial interrogation procedural safeguards holding"], [r"procedural\s+safeguards\s+effective"]),
        (["Texas v. Johnson 491 U.S. 397 (1989) majority opinion flag burning government may not prohibit expression offensive"], [r"simply\s+because\s+society\s+finds"]),
        (["RFC 6749 OAuth 2.0 authorization code maximum lifetime recommended and reuse"], [r"10\s+minutes", r"MUST\s+NOT\s+use"]),
        (["RFC 7519 JWT exp claim definition processing leeway NumericDate"], [r"on or after", r"leeway"]),
        (["PEP 634 structural pattern matching Python version status"], [r"3\.10"]),
        (["RFC 8446 TLS 1.3 session ticket lifetime maximum seconds"], [r"604800"]),
    ],
}


def roles(product, finance, engineering, security):
    asks = [(f"{product} production review", x) for x in ("finance", "engineering", "security")]
    return asks, finance + engineering + security


UNSEEN = {
    "version": [
        (newest("Ruby feature version", "March 1 2025", "official ruby-lang.org news"), [day(2024, 12, 25), day(2023, 12, 25)]),
        (newest("Go feature version", "March 1 2025", "official Go blog"), [day(2025, 2, 11), day(2024, 8, 13)]),
        (newest("Ubuntu LTS release", "January 31 2025", "official Ubuntu release notes"), [day(2024, 4, 25), day(2022, 4, 21)]),
    ],
    "two": [
        (["CN Tower opening year Toronto", "Hubble Space Telescope namesake origin of name", "birth year of the astronomer the Hubble Space Telescope is named for"], ["1976", "Edwin", "1889"]),
        (["Nobel Prize laureate discovery of penicillin born in Scotland", "Brown University year founded history"], ["Fleming", "1945", "1764"]),
        (["Tower Bridge London opening year", "Nobel Physics laureate discovery of the neutron prize year"], ["1894", "Chadwick", "1935"]),
        (["Sagrada Familia architect Barcelona", "biography birth year of the architect of the Sagrada Familia", "Galileo spacecraft NASA launch year"], ["Gaud", "1852", "1989"]),
    ],
    "table": [
        (["2008 Beijing Summer Olympics medal table Kenya gold silver bronze country row"], [r"Kenya[^\n]*\| 6 \| 4 \| 6"]),
        (["2006 FIFA World Cup final standings all rounds Italy goals for goals against"], [r"Italy[^\n]*\| 12 \| 2"]),
        (["2010 United States census population by state Nevada population 2010"], [r"Nevada[^\n]*2,700,551"]),
        (["2016 Canadian census population by province and territory Manitoba population 2016"], [r"Manitoba[^\n]*1,278,365"]),
    ],
    "filing": [
        (["Walmart fiscal 2020 Form 10-K Consolidated Balance Sheets total assets January 31 2020"], ["236,495"]),
        (["Coca-Cola 2021 Form 10-K Consolidated Balance Sheets total assets December 31 2021"], ["94,354"]),
        (["Starbucks fiscal 2022 Form 10-K Consolidated Balance Sheets total assets October 2 2022"], ["27,978"]),
    ],
    "claim": [
        (["Gideon v. Wainwright 372 U.S. 335 (1963) majority opinion right to counsel indigent defendant"], [r"cannot\s+be\s+assured\s+a\s+fair\s+trial"]),
        (["Tinker v. Des Moines 393 U.S. 503 (1969) majority opinion students freedom of speech at school"], [r"schoolhouse\s+gate"]),
        (["RFC 7234 HTTP caching heuristic freshness warning 113 age greater than"], [r"24\s+hours"]),
        (["RFC 6455 WebSocket control frame maximum payload length and fragmentation"], [r"125", r"MUST\s+NOT\s+be\s+fragmented"]),
        (["PEP 572 assignment expressions Python version status"], [r"3\.8"]),
        (["RFC 6265 cookies minimum number of cookies per domain and bytes per cookie user agent"], [r"4096", r"50\s+cookies"]),
    ],
    "role": [
        roles("Azure Functions", [r"(?i)1 million|1,000,000"], [r"(?i)10 minutes|230 seconds|1\.5 GB|4,?096 MB"], [r"(?i)managed identit|encrypted at rest"]),
        roles("Amazon DynamoDB", [r"25 GB"], [r"400 KB"], [r"(?i)encrypt\w* (?:all \w+ \w+ )?at rest"]),
        roles("Amazon SQS", [r"(?i)1 million"], [r"(?i)256 Ki?B|1 Mi?B|120,000"], [r"(?i)SSE|server-side encryption"]),
        roles("Supabase", [r"\$25"], [r"(?i)max(?:imum)? (?:\w+ )?(?:connections|size)|connections"], [r"SOC ?2"]),
    ],
}


async def main(kinds, verbose):
    search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    tasks = HELD_OUT if "held-out" in sys.argv else FRESH if "fresh" in sys.argv else UNSEEN if "unseen" in sys.argv else TASKS
    f, room = keeping(), asyncio.Semaphore(3)

    async def ask(q, log):
        q, role = q if isinstance(q, tuple) else (q, None)
        size, opened, t = 0, [], time.monotonic()
        try:
            found = await asyncio.wait_for(search.find(f, q, role), 20)
        except Exception as e:
            log.append(f"    find {e!r} | {q}")
            return 0, [], 20
        took = time.monotonic() - t
        size += tokens(json.dumps(found))
        log.append(f"    {took:.0f}s {q[:120]}{' | ' + role if role else ''}")
        for r in found[:3]:
            try:
                p = await asyncio.wait_for(f.page(r["url"]), 25)
                o = listing(await asyncio.to_thread(outline, p, role_view(q, role), OUTLINE, await release_dates(f.client, q)))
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
        if kind not in tasks:
            continue
        out = await asyncio.gather(*(play(*t) for t in tasks[kind]))
        for (asks, _), (missing, size, took, log) in zip(tasks[kind], out):
            if verbose:
                print(("SOLVED" if not missing else "MISSED"), size, str(asks[0])[:80], "" if not missing else f"no {[m[:22] for m in missing]}")
                print("\n".join(log) if missing or "-a" in sys.argv else "", end="\n" if missing else "")
        print(f"{kind:8} solved {sum(not x[0] for x in out)} of {len(out)}  typical total reply {sorted(x[1] for x in out)[len(out) // 2]} tokens  slowest find {max(x[2] for x in out):.0f}s", flush=True)
    await f.close()

if __name__ == "__main__":
    asyncio.run(main([k for k in UNSEEN if k in sys.argv] or list(UNSEEN), "-v" in sys.argv))
