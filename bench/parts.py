"""Is the first part offered from a known page the one that holds every fact? python bench/parts.py [new] [-v] [words]

The caller usually opens only the first part, so a part with two of three facts does not answer. SEEN pages were used to improve
the engine; NEW ones were written before the change they measure and were not looked at while making it.
"""
import asyncio, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bench.sources import keeping
from engine.library import release_dates
from engine.rank import get_slice, outline

W, R = "https://en.wikipedia.org/wiki/", "https://www.rfc-editor.org/rfc/"
SEEN = [
    ("https://www.sec.gov/Archives/edgar/data/12927/000001292719000010/a201812dec3110k.htm", "The Boeing Company FY2018 Form 10-K Consolidated Statements of Financial Position property plant and equipment net December 31 2018", ["12,645"]),
    (W + "2018_FIFA_World_Cup", "2018 FIFA World Cup final standings all rounds Croatia GF goals for", [r"Croatia[^\n]*\| 14 \| 9"]),
    (W + "2022_FIFA_World_Cup", "2022 FIFA World Cup final standings all rounds Morocco GA goals against", [r"Morocco[^\n]*\| 6 \| 5"]),
    (R + "rfc9110.html", "RFC 9110 HTTP semantics proxy transformed success cache validation section", [r"\b200\b", r"203", r"same (?:path|proxy|proxies)|through the same"]),
    (R + "rfc9111.html", "RFC 9111 calculating heuristic freshness fraction since Last-Modified and exception", ["10%", "explicit expiration"]),
    (R + "rfc9113.html", "RFC 9113 SETTINGS_MAX_FRAME_SIZE definition advertised values connection error", ["16,384", "16,777,215", "PROTOCOL_ERROR"]),
    ("https://peps.python.org/pep-0585/", "Python built-in collection generics enhancement proposal runtime version future annotations", [r"3\.9", r"3\.7"]),
    ("https://peps.python.org/pep-0594/", "accepted Python removing dead batteries standard library modules deprecation table asynchat audioop", ["asynchat[^\n]*3.12[^\n]*asyncio", r"audioop[^\n]*3\.13"]),
    ("https://www.iana.org/assignments/character-sets/character-sets.xhtml", "IANA character sets registry UTF-16BE UTF-16LE UTF-32BE UTF-32LE MIBenum", ["1013", "1014", "1018", "1019"]),
    ("https://www.iana.org/assignments/character-sets/character-sets.txt", "IANA character sets registry UTF-16BE UTF-16LE UTF-32BE UTF-32LE MIBenum", ["1013", "1014", "1018", "1019"]),
    (W + "I._M._Pei", "biography birth year of the architect who designed the Louvre Pyramid", ["1917"]),
    ("https://static.case.law/f3d/415/html/1303-01.html", "Phillips v. AWH Corp., 415 F.3d 1303 (Fed. Cir. 2005) person of ordinary skill reads claim term in context of entire patent specification", [r"not only in the context of the particular claim"]),
    ("https://static.case.law/us/347/html/0483-01.html", "Brown v. Board of Education, 347 U.S. 483 (1954) majority opinion racially segregated public school facilities holding", ["inherently unequal"]),
    ("https://static.case.law/us/372/html/0335-01.html", "Gideon v. Wainwright 372 U.S. 335 (1963) majority opinion indigent defendant fair trial counsel supplied", ["cannot be assured a fair trial"]),
    ("https://www.sqlite.org/changes.html", "previous to newest SQLite 3.x minor series initial release as of June 1 2025 official SQLite release log", ["2025-02-06"]),
]
NEW = [
    ("https://www.sec.gov/Archives/edgar/data/354950/000035495020000015/hd-2019x10kxbody.htm", "The Home Depot FY2019 Form 10-K Consolidated Balance Sheets net property and equipment February 2 2020", ["22,770"]),
    (W + "1998_FIFA_World_Cup", "1998 FIFA World Cup final standings all rounds France GF goals for", [r"France[^\n]*\| 15 \| 2"]),
    (W + "2014_FIFA_World_Cup", "2014 FIFA World Cup final standings all rounds Netherlands GA goals against", [r"Netherlands[^\n]*\| 15 \| 4"]),
    (R + "rfc9110.html", "RFC 9110 status code response content too large server retry temporary condition header", ["413", "Retry-After"]),
    (R + "rfc9111.html", "RFC 9111 Age header field definition seconds presence not validated by origin", [r"Age", "seconds", "origin server"]),
    (R + "rfc9113.html", "RFC 9113 SETTINGS_ENABLE_PUSH definition initial value connection error other than 0 or 1", [r"initial value[^.]*1", "PROTOCOL_ERROR"]),
    (R + "rfc9113.html", "RFC 9113 SETTINGS_INITIAL_WINDOW_SIZE definition initial value maximum connection error", ["65,535", "FLOW_CONTROL_ERROR"]),
    (R + "rfc6455.html", "RFC 6455 WebSocket close status code 1009 meaning", ["1009", "too big"]),
    ("https://peps.python.org/pep-0572/", "PEP 572 assignment expressions Python version status accepted", [r"3\.8"]),
    ("https://peps.python.org/pep-0615/", "PEP 615 IANA time zone database standard library module name Python version", ["zoneinfo", r"3\.9"]),
    ("https://www.iana.org/assignments/service-names-port-numbers/service-names-port-numbers.txt", "IANA port numbers registry imaps pop3s tcp", ["993", "995"]),
    ("https://www.iana.org/assignments/http-methods/http-methods.xhtml", "IANA HTTP method registry PATCH LINK safe idempotent reference", ["RFC5789|RFC 5789", "PATCH[^\n]*no", "LINK"]),
    (W + "Zaha_Hadid", "biography birth year of the architect who designed the Heydar Aliyev Center", ["1950"]),
    ("https://static.case.law/us/384/html/0436-01.html", "Miranda v. Arizona 384 U.S. 436 (1966) majority opinion custodial interrogation procedural safeguards privilege against self-incrimination", ["procedural safeguards effective"]),
    ("https://static.case.law/us/347/html/0483-01.html", "Brown v. Board of Education 347 U.S. 483 (1954) majority opinion education most important function of state and local governments", ["most important function of state and local"]),
    ("https://static.case.law/us/376/html/0254-01.html", "New York Times Co. v. Sullivan 376 U.S. 254 (1964) opinion public official damages defamatory falsehood official conduct actual malice", [r"knowledge that it was false"]),
]


async def main(cases, verbose):
    f = keeping()

    async def one(url, q, facts):
        try:
            p = await f.page(url)
        except Exception as e:
            return url, q, None, [repr(e)], "", 0
        o = await asyncio.to_thread(outline, p, q, 6, await release_dates(f.client, q))
        text = get_slice(p, o[0]["slice_id"]).content if o else ""
        every = "\n".join(s.content for s in p.slices)
        return url, q, [x for x in facts if not re.search(x, text)], [x for x in facts if not re.search(x, every)], text, o[0]["tokens"] if o else 0
    rows = [await one(*c) for c in cases]
    for url, q, missing, nowhere, text, size in rows:
        print("ok  " if missing == [] else "MISS", size, url[8:].rsplit("/", 2)[-1][:40] or url[-30:], "|", q[:70], "|", missing or "", f"not on the page at all: {nowhere}" if nowhere else "")
        if verbose and missing != []:
            print("       >", re.sub(r"\s+", " ", text)[:400])
    print(f"first part answers: {sum(r[2] == [] for r in rows)} of {len(rows)}")
    await f.close()

if __name__ == "__main__":
    want = [a for a in sys.argv[1:] if a not in ("new", "-v")]
    asyncio.run(main([c for c in (NEW if "new" in sys.argv else SEEN) if not want or re.search("|".join(want), c[0] + c[1])], "-v" in sys.argv))
