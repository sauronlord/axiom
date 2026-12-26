"""Places worth asking directly: the US company filings archive, and Wikipedia for tables and well-known things.

A web search tends to return pages that talk about a filing or a table. These lookups go to the document itself.
Both are free and need no key.
"""
import asyncio
import datetime as dt
import re
import weakref
import time
import logging
from urllib.parse import quote, urlsplit

import httpx
from bs4 import BeautifulSoup

from .page import parse_date

log = logging.getLogger("engine")

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DAY = re.compile(rf"\b(?:(?:{MONTHS}) \d{{1,2}},? \d{{4}}|\d{{1,2}} (?:{MONTHS}) \d{{4}}|\d{{4}}-\d\d-\d\d)\b")

# ---------- company filings ----------
FILING = re.compile(r"\b(?:10-?[KQ]|20-?F|annual report|quarterly report|balance sheets?|income statement|cash flow statement|statements? of (?:financial|operations|income|cash|earnings)|SEC filing|FY ?\d{2,4}|fiscal (?:year )?\d{4})\b", re.I)
FORM = re.compile(r"\b(10-?[KQ]|20-?F)\b", re.I)
ENDINGS = set("inc corp corporation co company companies ltd limited plc llc lp sa nv ag the com new de md holdings holding group trust incorporated".split())
COMPANIES = {"at": 0, "names": {}, "tickers": {}}


def plain_name(text):
    """The words of a company's name, without endings such as Inc."""
    ws = re.findall(r"[a-z0-9&]+", re.sub(r"['’]s?\b", "", text.lower()).replace(".com", " ").split("/")[0])
    while len(ws) > 1 and (ws[-1] in ENDINGS or ws[-1] in ("&", "and")):  # "Merck & Co., Inc." is said as "Merck"
        ws.pop()
    return tuple(ws[1:] if len(ws) > 1 and ws[0] == "the" else ws)


ACCOUNTS = set("""consolidated balance balances sheet sheets statement statements annual quarterly report reports form fiscal year total assets
    liabilities goodwill inventory inventories cash income earnings revenue revenues equity debt operating financial item note table notes shares stock
    property equipment current value fair january february march april june july august september october november december""".split())


async def companies(client):
    if time.monotonic() - COMPANIES["at"] > 86400 or not COMPANIES["names"]:
        r = await client.get("https://www.sec.gov/files/company_tickers.json", timeout=6)
        r.raise_for_status()
        names, tickers, words = {}, {}, {}
        for rank, x in enumerate(r.json().values()):  # largest first, so a shared name means the larger company
            if n := plain_name(x["title"]):
                names.setdefault(n, x["cik_str"])
                for w in set(n):
                    words.setdefault(w, {}).setdefault(x["cik_str"], rank)
            tickers.setdefault(x["ticker"], x["cik_str"])
        COMPANIES.update(at=time.monotonic(), names=names, tickers=tickers, words={
            w: next(iter(c)) for w, c in words.items() if len(w) > 3 and len(c) <= 4 and min(c.values()) < 1000 and w not in ACCOUNTS})
    return COMPANIES


def which_company(query, known, short=False):
    """The company the question names. The longest name wins, and it must be written as a name."""
    raw = re.findall(r"[A-Za-z0-9&]+", re.sub(r"['’]s?\b", "", query).replace(".com", " "))
    low, best = [w.lower() for w in raw], None
    for a in range(len(raw)):
        if not (raw[a][0].isupper() or raw[a][0].isdigit()):
            continue
        for b in range(min(len(raw), a + 6), a, -1):
            if best and b - a <= best[0]:
                break
            if (cik := known["names"].get(tuple(low[a:b]))) and (b - a > 1 or len(raw[a]) > 2 and low[b:b + 1] != ["of"]):  # "City of Boston" is not the company City
                best = (b - a, cik)
                break
    if best:
        return best[1]
    if cik := next((known["tickers"][w] for w in raw if w.isupper() and len(w) > 2 and w in known["tickers"]), None):
        return cik
    # "Cisco" for Cisco Systems, "Disney" for Walt Disney: beside the name of a form, one word is enough when hardly any other company has it.
    return next((known["words"][l] for w, l in zip(raw, low) if w[0].isupper() and l in known.get("words", {})), None) if short else None


def asked_period(query):
    """(exact date or None, fiscal year or None)"""
    days = [d for m in DAY.finditer(query) if (d := parse_date(m[0]))]
    m = re.search(r"\b(?:FY ?|fiscal (?:year )?)(\d{4}|\d{2})\b", query, re.I) or re.search(r"\b((?:19|20)\d\d)(?:['’]s)? (?:Form )?(?:10-?[KQ]|20-?F|annual|quarterly)", query, re.I) \
        or re.search(r"\b((?:19|20)\d\d)\b", query)
    return max(days, default=None), int(m[1]) + (2000 if len(m[1]) == 2 else 0) if m else None


def pick_filings(rows, form, day, year):
    """The filings that cover the period asked about: [(period end, accession number, main file)]"""
    rows = [r for r in rows if r[0] == form and r[1]] or [r for r in rows if r[0] in ("20-F", "40-F") and r[1] and form == "10-K"]
    if day:
        gap = lambda r: abs((dt.date.fromisoformat(r[1]) - dt.date.fromisoformat(day)).days)
        if near := [r for r in rows if gap(r) <= 10]:
            return [min(near, key=gap)[1:]]
        # A balance sheet also shows the year before, so the next report still has the figure.
        if later := [r for r in rows if r[1] > day and gap(r) < 400]:
            return [min(later, key=gap)[1:]]
    if year:
        # A year that ends in January or February may be called by either number.
        same = [r[1:] for r in rows if r[1][:4] == str(year)]
        early = [r[1:] for r in rows if r[1][:4] == str(year + 1) and r[1][5:7] in ("01", "02")]
        return (early + same)[:2] if form == "10-K" else same[:3]
    return [r[1:] for r in rows[:1]]


FILED = {}  # a company's list of reports, kept for an hour: {file name: (when it was read, the list)}


async def filings(client, query):
    """The report itself, from the SEC's archive, when a question is about a company's accounts."""
    if not FILING.search(query):
        return []
    cik = which_company(FORM.sub(" ", query), await companies(client), bool(FORM.search(query)))
    if not cik:
        return []

    async def table(name):
        at, kept = FILED.get(name, (-1e9, None))
        if time.monotonic() - at > 3600:
            if len(FILED) > 40:
                FILED.clear()
            kept = (await polite(client, f"https://data.sec.gov/submissions/{name}", timeout=5)).json()
            FILED[name] = time.monotonic(), kept
        return kept
    data = await table(f"CIK{cik:010d}.json")
    as_rows = lambda f: list(zip(f["form"], f["reportDate"], f["accessionNumber"], f["primaryDocument"]))
    m, (day, year) = FORM.search(query), asked_period(query)
    form = m[1].upper().replace("-", "").replace("10", "10-").replace("20", "20-") if m else "10-Q" if re.search(r"quarterly report", query, re.I) else "10-K"
    got = pick_filings(as_rows(data["filings"]["recent"]), form, day, year)
    exact = bool(got) and (not day or abs((dt.date.fromisoformat(got[0][0]) - dt.date.fromisoformat(day)).days) <= 10)
    if not exact and (y := int(day[:4]) if day else year):
        for old in data["filings"]["files"]:
            if old["filingFrom"][:4] <= str(y + 1) and old["filingTo"][:4] >= str(y):
                got = pick_filings(as_rows(await table(old["name"])), form, day, year) or got
    out = []
    for end, number, main in got:
        folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{number.replace('-', '')}/"
        title = f"{data['name']} {form} for the period ended {end}"
        # Some companies put the accounts in an "annual report to shareholders" filed beside the form.
        for extra in await exhibits(client, folder, number):
            out.append({"url": extra, "title": f"{title}, annual report (exhibit 13)", "snippet": "", "original": True, "date": end})
        out.append({"url": folder + main, "title": title, "snippet": "", "original": True, "date": end})
    return out[:3]


async def exhibits(client, folder, number):
    try:
        r = await client.get(f"{folder}{number}-index.htm", timeout=2.5)
        rows = BeautifulSoup(r.text, "lxml").find_all("tr") if r.status_code == 200 else []
    except Exception:
        return []
    out = []
    for tr in rows:
        cells = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
        a = tr.find("a", href=re.compile(r"\.html?$"))
        if a and any(re.fullmatch(r"EX-13(?:\.\d+)?", c) for c in cells):
            out.append(folder + a["href"].rsplit("/", 1)[-1])
    return out[:1]


# ---------- Wikipedia ----------
SMALL = r"(?:of|the|de|du|la|le|for|and|on|in|at|d['’])"
BIG = "[A-ZÀ-ÖØ-ÞĀČĎĐĒĘĚĞĪİŁŃŇŌŐŘŚŞŠŤŪŮŰŹŻŽ]"  # a capital letter, in "Øresund" as well
PHRASE = re.compile(rf"(?:\b(?:19|20)\d\d )?\b{BIG}[\w'’.\-]*(?:(?: {SMALL}){{0,2}} (?:(?:[dl]['’])?{BIG}[\w'’.\-]*|(?:19|20)\d\d))*(?: (?:19|20)\d\d)?")
KEYS = re.compile(r"\b(?:medal|medals|table|census|population|standings|ranking|rankings|championship|cup|election|list|record|records|centuries|season|qualification|discography|episodes)\b", re.I)
OPENERS = re.compile(r"^(?:In|Per|From|Using|Use|What|Which|Who|When|Where|How|As|Give|The|On|At|Does|Did|Is|Are|Was|Were|A|An|Label|Answer|Report|Cite|Do|For|Name|Per)\b\s*")


def phrases(query):
    """The names a question uses, such as "2016 Canadian census" or "Golden Gate Bridge"."""
    out = []
    for m in PHRASE.finditer(query):
        t = m[0]
        while (cut := OPENERS.sub("", t)) != t and cut:
            t = cut
        t = re.sub(r"['’]s$", "", t.strip(" .,"))
        if t and not OPENERS.fullmatch(t + " ") and len(t) > 2 and not re.fullmatch(rf"\d{{4}}|(?:{MONTHS})(?: \d+)?", t) and t not in out:
            out.append(t)
    return out


BUILT = "Bridge|Tower|Museum|Memorial|Monument|Cathedral|Palace|Telescope|Stadium|Castle|Temple|Library|Opera House|Railway|Canal|Dam|Airport|University|Observatory"


THINGS = "spacecraft|space probe|probe|rover|lander|satellite|telescope|orbiter|bridge|tower|river|mountain|volcano|island|lake|dam|canal|museum|programming language|earthquake|hurricane"
BODIES = re.compile(r"(?:[A-Z]{3,}|.*\b(?:Service|Agency|Administration|Department|Ministry|Commission|Bureau|Consortium|Foundation|Authority))$")  # organisations, named beside the thing itself


def encyclopedia(query):
    """Articles that may exist about the things a question names, likeliest first. One that does not exist is dropped when it is opened."""
    best, keys = {}, {k.lower() for k in KEYS.findall(query)}
    names = [x for n in phrases(query) for x in dict.fromkeys((n, re.sub(r"(?: (?:[A-Z]{3,}|Inc\.?|National|U\.S\.))+$", "", n), re.sub(rf"^(.*\b(?:{BUILT}))(?: [A-Z][\w.]*)+$", r"\1", n)))]  # "James Webb Space Telescope NASA", "Tower Bridge London"
    for m in re.finditer(rf"\b([A-Z][\w'’\-]+(?: [A-Z\d][\w'’\-]*){{0,2}}) ({THINGS})\b", query):  # "Galileo spacecraft" is not about Galileo
        names = [f"{m[1]} {m[2]}"] + [n for n in names if n != m[1]]
    for n in names:
        short = re.search(r"\b(?:19|20)\d\d [A-Z].*", n)  # "Rio 2016 Summer Olympics" is listed as "2016 Summer Olympics"
        moved = re.fullmatch(r"(.+?) ((?:19|20)\d\d)", n)
        event = re.search(r"\b((?:19|20)\d\d) (?:[A-Z][\w.]* ){1,3}?((?:Summer|Winter) (?:Olympics|Olympic Games|Paralympics))\b", n)
        t = f"{event[1]} {event[2]}".replace("Olympic Games", "Olympics") if event else short[0] if short else f"{moved[2]} {moved[1]}" if moved else n
        if not re.search(r"\d{4}", t):
            guesses = [(t, 1 + .1 * min(4, len(t.split())))]  # "Golden Gate Bridge" says more than "Kenya"
        else:
            guesses = [(t, 2)]
            if keys & {"medal", "medals"}:
                guesses.append((f"{t} medal table", 3))
            if "census" in keys and "census" not in t.lower():
                guesses.append((f"{t} census", 3))
        for g, k in guesses:
            best[g] = max(k * (.3 if len(names) > 1 and BODIES.match(g) and not re.match(re.escape(g), query) else 1), best.get(g, 0))
    whole = [n for n in phrases(query) if not re.search(r"\d", n)]
    if len(whole) == 2 and min(len(n.split()) for n in whole) == 1 and not keys:  # "Oxford ... University College" is listed as "University College, Oxford"
        place, thing = sorted(whole, key=lambda n: len(n.split()))
        if re.search(rf"\b(?:{BUILT}|College|School|Church|Abbey|Hall|Hospital|Market|Station|Park|Square)$", thing) and place not in thing:
            best[f"{thing}, {place}"] = 1.6
    for g in best:  # "the longest river within British Columbia" is not about British Columbia
        if re.search(rf"\b(?:in|within|near|between|across|inside|outside) (?:the )?{re.escape(g)}\b", query) and not keys:
            best[g] *= .3
    order = sorted(best.items(), key=lambda x: -x[1])[:5]
    return [{"url": "https://en.wikipedia.org/wiki/" + quote(t.replace(" ", "_"), safe="()_,'"), "title": t, "snippet": "", "reference": k} for t, k in order]


NEWEST = re.compile(r"\b(?:newest|latest|most recent|current|first (?:released|ship\w*|stable)|(?:initial|final|stable|general) releases?|release dates?|released|c[ao]me out|LTS)\b", re.I)
COUNTS = {"two": 2, "three": 3, "2": 2, "3": 3}
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
products = {}


def as_of(query):
    """The day a question asks to be answered for: "As of March 1, 2025, ...\""""
    m = re.search(r"\bas (?:of|at) (?:(\d{4}-\d\d-\d\d)|([A-Z][a-z]+) (\d{1,2}),? (\d{4})|(\d{1,2}) ([A-Z][a-z]+) (\d{4}))", query, re.I)
    if not m:
        return None
    if m[1]:
        return m[1]
    month, day, year = (m[2], m[3], m[4]) if m[2] else (m[6], m[5], m[7])
    return f"{year}-{MONTH_NAMES.index(month.title()) + 1:02d}-{int(day):02d}" if month.title() in MONTH_NAMES else None


def written(day, around=0):
    """The usual ways to write a date, to look for it in a page. `around` also accepts the days next to it, since time zones make two sources differ."""
    if around:
        first = dt.date.fromisoformat(day)
        return re.compile("|".join(written((first + dt.timedelta(days=n)).isoformat()).pattern for n in range(-around, around + 1)), re.I)
    y, m, d = day.split("-")
    name = MONTH_NAMES[int(m) - 1]
    return re.compile(rf"{day}|\b(?:{name}|{name[:3]}\.?) 0?{int(d)}(?:st|nd|rd|th)?,? {y}|\b0?{int(d)}(?:st|nd|rd|th)?[ -](?:{name}|{name[:3]})\.?,?[ -]{y}|{y}/{m}/{d}", re.I)


def which_product(query, slugs):
    """The product a question names, written with a capital as names are: (its short name, how the question writes it)"""
    best = None
    for m in re.finditer(r"\b(?:[a-z]{1,4})?[A-Z][\w.+#]*", query):  # "macOS" and "jQuery" too
        said = query[m.start():].split()
        for n in (3, 2, 1):
            text = re.sub(r"[,;:?!]|\.$|'s$", "", " ".join(said[:n]))
            for slug in (text.lower().replace(" ", "-").replace(".", ""), text.lower().replace(" ", "-"), text.lower().replace(" ", "")):
                if slug in slugs and (best is None or len(slug) > len(best[0])):
                    best = (slug, text)
    return best


PREVIOUS = re.compile(r"\b(?:previous|prior|preceding|second)[ -](?:to )?(?:the )?(?:newest|latest|most recent)|\b(?:one|version|series|release|line) before the (?:newest|latest|most recent)", re.I)


def wanted(query):
    """Which places in a newest-first list a question asks for: the first, the one before it, or the first two."""
    m = re.search(r"\b(two|three|2|3) (?:\w+ ){0,2}(?:newest|latest|most recent)|\b(?:newest|latest|most recent) (two|three|2|3)\b", query, re.I)
    if m:
        return slice(0, COUNTS[(m[1] or m[2]).lower()])
    return slice(1, 2) if PREVIOUS.search(query) else slice(0, 1)


def same_version(a, b):
    return re.sub(r"(?:\.0)+$", "", a) == re.sub(r"(?:\.0)+$", "", b)


def pick_releases(rows, query, day=None):
    """The release lines asked about, newest first: the ones named, or the newest that were out on the day."""
    day = day or dt.date.today().isoformat()
    rows = [(str(r["name"]), r["releaseDate"], (r.get("ltsFrom") or "") <= day if r.get("isLts") else False) for r in rows if isinstance(r.get("releaseDate"), str)]
    plain = re.sub(r"\b(?:19|20)\d\d\b|\b(?:" + MONTHS + r") \d{1,2}\b|\b\d{1,2} (?:" + MONTHS + r")\b|\b\d+(?:\.\d+)*\.x\b", " ", query)
    named = [r for r in rows if re.search(rf"(?<![\d.]){re.escape(r[0])}(?!\d|\.\d)", plain) and ("." in r[0] or re.search(rf"[A-Za-z+#] {re.escape(r[0])}\b", plain))]
    if named:
        return named[:2]
    out = [r for r in rows if r[1] <= day]
    if re.search(r"\bLTS\b|long[- ]term", query):
        out = [r for r in out if r[2]]
    if m := re.search(r"\b(\d+)\.x\b", query):  # a calendar that only lists "3" cannot tell 3.1 from 3.2
        out = [r for r in out if r[0].startswith(m[1] + ".")]
    return sorted(out, key=lambda r: r[1], reverse=True)[wanted(query)]


SAID_ALONE = {"Nobel": "Nobel Prize"}  # one word that is always short for something, where Wikipedia lists many
OWN = {}
QUEUE = weakref.WeakKeyDictionary()  # one short queue for each event loop


RESTING = {}  # services that turned us away: asking again at once only prolongs it


async def polite(client, url, tries=3, **ask):
    """Asks a public service, a few requests at a time and again after a pause: Wikimedia and the SEC refuse a caller who sends many at once."""
    host = urlsplit(url).hostname
    if RESTING.get(host, 0) > time.monotonic():
        raise httpx.HTTPError(f"{host} asked for a pause")
    room = QUEUE.setdefault(asyncio.get_running_loop(), {}).setdefault("sec.gov" in url, asyncio.Semaphore(5 if "sec.gov" in url else 2))
    for n in range(tries):
        async with room:
            r = await client.get(url, **ask)
        busy = r.status_code == 429 or r.status_code == 403 and "sec.gov" in url and not n  # the SEC says "forbidden" when it means "slower"
        if not busy or n == tries - 1:
            break
        wait = r.headers.get("retry-after", "")
        await asyncio.sleep(min(3, max(1, int(wait))) if wait.isdigit() else .7 * (n + 1))
    if r.status_code >= 400:
        log.warning("%s refused a lookup: HTTP %s", host, r.status_code)
        if r.status_code == 429:
            RESTING[host] = time.monotonic() + 15
    r.raise_for_status()
    return r


def official(page):
    """The website that an encyclopedia article gives as its subject's own: the link whose text is the address itself, or says so."""
    for u, text in page.links:
        host = (urlsplit(u).hostname or "").removeprefix("www.")
        if not host or re.search(r"(?:^|\.)(?:wiki\w*|archive|worldcat)\.org$", host):
            continue
        plain = re.sub(r"\s|^https?://|/$", "", text.lower()).removeprefix("www.")
        if plain == host or plain.startswith(host + "/") or re.match(r"official (?:\w+ )?(?:web)?site\b", text, re.I):
            return host
    return None


async def own_sites(client, query, most=2, tries=3):
    """The websites of the organisations and places a question names, as Wikidata records them: [host]

    "Statue of Liberty National Park Service" leads to nps.gov. No list of sites is kept here."""
    from .facts import asked_kinds
    names, dated = [], bool(asked_kinds(query))
    for n in phrases(query):
        if dated and re.search(rf"\b(?:in|within|near|between|across|inside|outside) (?:the )?{re.escape(n)}\b", query):
            continue  # a government's website knows little about one river of the country
        n = SAID_ALONE.get(n.split()[0], n) if n.split()[0] in SAID_ALONE else n
        short = re.findall(r"\b[A-Z]{3,}\b", n)  # "Spitzer Space Telescope NASA" names two things
        rest = re.sub(r"(?: [A-Z]{3,})+$", "", n)
        built = re.sub(rf"^(.*\b(?:{BUILT}))(?: [A-Z][\w.]*)+$", r"\1", rest)
        inside = re.findall(rf"[A-Z][\w'’]*(?: (?:of|the|for|[A-Z][\w'’]*))* (?:Service|Agency|Institute|Foundation|Commission|Administration|Department|Museum|University|Society|Committee|Organi[sz]ation|Association|Authority|Bureau|Council|Center|Centre)\b", rest)
        names += [x for x in (*short, *inside, built, rest) if len(x) > 2]
        if len(ws := rest.split()) > 3 and inside:  # two names run together: "Statue of Liberty National Park Service"
            names += [" ".join(ws[k:]) for k in range(1, len(ws) - 1) if ws[k][0].isupper()] + [" ".join(ws[:k]) for k in range(len(ws) - 1, 1, -1) if ws[k - 1][0].isupper()]
        if len(rest.split()) == 3:  # "Google Cloud Run" may have no site of its own, but "Google Cloud" has
            names.append(rest.rsplit(" ", 1)[0])
    names = list(dict.fromkeys(names))[:20]
    ask = [n for n in names if n not in OWN]
    if ask:
        if len(OWN) > 2000:
            OWN.clear()

        def note(n, claims):
            claims = sorted((c for c in claims.get("P856", []) if c["rank"] != "deprecated"), key=lambda c: c["rank"] != "preferred")
            url = next((v for c in claims if (v := c["mainsnak"].get("datavalue", {}).get("value"))), "")
            OWN[n] = (urlsplit(url).hostname or "").removeprefix("www.")
        # One question to Wikidata settles the names that are written like the title of an article.
        titled = {}
        try:
            r = await polite(client, "https://www.wikidata.org/w/api.php", tries=tries, timeout=4, params={"action": "wbgetentities", "sites": "enwiki", "titles": "|".join(ask), "props": "claims|sitelinks", "sitefilter": "enwiki", "format": "json"})
            titled = {x["sitelinks"]["enwiki"]["title"]: x.get("claims", {}) for x in r.json().get("entities", {}).values() if x.get("sitelinks", {}).get("enwiki")}
        except httpx.HTTPError:
            pass  # it is in the log
        for n in ask:
            if n in titled:
                note(n, titled[n])
        ask = [n for n in ask if n not in titled]
    if any(OWN.get(n) for n in names):
        ask = [n for n in ask if n.isupper()]
    if ask:
        # Wikipedia knows that "IANA" is the Internet Assigned Numbers Authority. Wikidata on its own does not.
        # It turns away a caller who asks often, and then what is known already has to do.
        try:
            r = await polite(client, "https://en.wikipedia.org/w/api.php", tries=tries, timeout=4, params={"action": "query", "titles": "|".join(ask), "redirects": 1, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json", "formatversion": 2})
            q = r.json().get("query", {})
            leads = {x["from"]: x["to"] for x in q.get("normalized", []) + q.get("redirects", []) if not x.get("tofragment")}
            item = {x["title"]: x["pageprops"]["wikibase_item"] for x in q.get("pages", []) if x.get("pageprops", {}).get("wikibase_item")}
            full = {n: item.get(leads.get(leads.get(n, n), leads.get(n, n))) for n in ask}
            known = {}
            if ids := list(dict.fromkeys(i for i in full.values() if i)):
                r = await polite(client, "https://www.wikidata.org/w/api.php", tries=tries, timeout=4, params={"action": "wbgetentities", "ids": "|".join(ids), "props": "claims", "format": "json"})
                known = r.json().get("entities", {})
            for n in ask:
                note(n, known.get(full[n], {}).get("claims", {}))
        except httpx.HTTPError:
            pass  # it is in the log
    return list(dict.fromkeys(OWN[n] for n in names if OWN.get(n)))[:most]


def makers_site(product):
    """The site of the people who make it, as the calendar links to it."""
    links = [product.get("links", {}).get("releasePolicy") or ""] + [(r.get("latest") or {}).get("link") or "" for r in product["releases"][:5]]
    hosts = [(urlsplit(u).hostname or "").removeprefix("www.") for u in links]
    return next((".".join(h.split(".")[-2:]) for h in hosts if h and not h.endswith(("github.com", "endoflife.date", "wikipedia.org", "gitlab.com"))), None)


looked_up = {}


async def releases(client, query):
    """The same lookup serves a search and the pages opened after it, so its result is kept for the day."""
    key = query, dt.date.today()
    if key not in looked_up:
        if len(looked_up) > 500:
            looked_up.clear()
        looked_up[key] = await look_up_releases(client, query)
    return looked_up[key]


async def release_dates(client, query, seconds=2):
    """[(release line, day)] that a question is about, or [] when unknown or slow. They only say where on a page to look."""
    try:
        return (await asyncio.wait_for(releases(client, query), seconds))[2]
    except Exception:
        return []


OWNER = {}


async def packaged(client, query):
    """The same for software the calendar does not list, from the npm and PyPI records of when each version was published."""
    for name in [n for n in phrases(re.split(r"\bas of\b", query)[0]) if len(n.split()) <= 2][:2]:
        for system in ("npm", "pypi"):
            r = await client.get(f"https://api.deps.dev/v3/systems/{system}/packages/{quote(name.lower().replace(' ', '-'), safe='')}", timeout=5)
            if r.status_code != 200:
                continue
            lines = {}
            for v in r.json().get("versions", []):
                m = re.fullmatch(r"(\d+\.\d+)\.\d+", v["versionKey"]["version"])  # stable ones only
                if m and v.get("publishedAt"):
                    lines[m[1]] = min(lines.get(m[1], "9"), v["publishedAt"][:10])
                    some = v["versionKey"]["version"]
            if len(lines) >= 8:  # a small package that happens to have the name is not what was meant
                site, r = await asyncio.gather(asyncio.wait_for(own_sites(client, name), 2), client.get(f"{r.url}/versions/{some}", timeout=3), return_exceptions=True)
                site = next(iter(site), None) if isinstance(site, list) else None
                # its code lives with whoever makes it: github.com/microsoft/TypeScript
                repo = next((x["url"] for x in r.json().get("links", []) if x.get("label") == "SOURCE_REPO"), "") if getattr(r, "status_code", 0) == 200 else ""
                OWNER[name] = (re.search(r"git(?:hub|lab)\.com[/:]([\w\-]+)/", repo) or ["", ""])[1].title()
                return name, site, [(c, d) for c, d, _ in pick_releases([{"name": c, "releaseDate": d} for c, d in lines.items()], query, as_of(query))]
    return None


async def load_products(client):
    if not products:
        r = await client.get("https://endoflife.date/api/all.json", timeout=5)
        r.raise_for_status()
        products.update(dict.fromkeys(r.json()))


async def look_up_releases(client, query):
    """Which releases a question is about, and the maker's site, from the public calendar at endoflife.date.

    The calendar only says where to look: the maker's own page is what gets opened and cited."""
    none = None, None, []
    if not NEWEST.search(query) or not re.search(r"\b(?:versions?|releases?d?|series|LTS|ship\w*|c[ao]me out)\b", query):
        return none

    async def get(path):
        r = await client.get(f"https://endoflife.date/api/{path}", timeout=5)
        r.raise_for_status()
        return r.json()
    await load_products(client)
    found = which_product(query, products)
    if not found:
        return await packaged(client, query) or none
    product = (await get(f"v1/products/{found[0]}"))["result"]
    return found[1], makers_site(product), [(cycle, day) for cycle, day, _ in pick_releases(product["releases"], query, as_of(query))]
