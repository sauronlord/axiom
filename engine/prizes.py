"""Nobel prizes, from the public database at api.nobelprize.org.

A question often describes a laureate ("born in Northampton, structure of DNA") instead of giving the name, which a web search cannot
match. The database only says which official page to open; what the caller reads and cites is that page.
"""
import asyncio
import re
import time

FIELDS = {"physics": r"physics", "chemistry": r"chemistry", "medicine": r"medicine|physiology", "literature": r"literature",
          "peace": r"peace", "economic-sciences": r"economics?|economic sciences"}
KNOWN = {"at": 0, "rows": []}
loading = asyncio.Lock()


def read(data):
    """[(category, year, name, address, field texts)] with one row for each prize a laureate received"""
    said = lambda x: (x or {}).get("en") or ""
    out = []
    for l in data.get("laureates", []):
        start = l.get("birth") or l.get("founded") or {}
        place = start.get("place") or {}
        name = said(l.get("knownName")) or said(l.get("orgName"))
        where = " ".join(dict.fromkeys(said(place.get(k)) for k in ("city", "cityNow", "country", "countryNow", "locationString")))
        sex = {"female": "woman female her mother daughter wife", "male": "man male his father son husband"}.get(l.get("gender"), "organisation organization committee")
        for p in l.get("nobelPrizes", []):
            kind = next((k for k, pattern in FIELDS.items() if re.search(pattern, said(p.get("category")), re.I)), None)
            if kind and l.get("fileName"):
                out.append((kind, int(p["awardYear"]), name, f"https://www.nobelprize.org/prizes/{kind}/{p['awardYear']}/{l['fileName']}/facts/",
                            (f"{name} {said(l.get('fullName'))}", where, said(p.get("motivation")), sex)))
    return out


async def load(client):
    async with loading:
        if not KNOWN["rows"] or time.monotonic() - KNOWN["at"] > 86400:
            r = await client.get("https://api.nobelprize.org/2.1/laureates", params={"limit": 1500, "format": "json"}, timeout=9)
            r.raise_for_status()
            KNOWN.update(rows=read(r.json()), at=time.monotonic())
    return KNOWN["rows"]


def pick(rows, query, most=2):
    """The laureates a question describes, best first, or [] when nothing in it tells one from another."""
    from .rank import bm25, words
    kinds = [k for k, pattern in FIELDS.items() if re.search(rf"\b(?:{pattern})\b", query, re.I)]
    rows = [r for r in rows if not kinds or r[0] in kinds]
    if re.search(r"\bborn\b|\bbirth\b|\bfounder\b", query, re.I):  # a person, though the question may name the organisation they started
        rows = [r for r in rows if not r[4][3].startswith("organisation")]
    years = {int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", query)}
    general = set(words("Nobel prize prizes laureate co-laureate co laureates award awarded year date birth born first discovery work discoveries "
                        "who which physics chemistry medicine physiology literature peace economics sciences facts later previous joint shared recipient founder founded"))
    q = [w for w in words(query) if w not in general and not w.isdigit()]
    if not rows or not q:
        return []
    start = min(r[1] for r in rows)
    earliest = bool(re.search(r"\bfirst (?:ever )?Nobel\b|\b(?:very )?first \w+ (?:Nobel|prize)|\binaugural\b", query, re.I))
    def short(text):  # "human immunodeficiency virus" is asked for as HIV
        first = [w[0].lower() for w in re.findall(r"[^\W\d_]+", text)]
        return [c for c in caps if any(first[i:i + len(c)] == list(c) for i in range(len(first)))]
    caps = {w for w in q if re.search(rf"\b{re.escape(w.upper())}\b", query) and 3 <= len(w) <= 5}
    docs = [[(words(n), 3), (words(w), 2), (words(m) + short(m), 1.5), (words(s), .4)] for *_, (n, w, m, s) in rows]
    scored = []
    named = [set(words(m[0])) - general for m in re.finditer(r"[A-Z][\w'’\-]+(?: (?:of |the )*[A-Z][\w'’\-]+)+", re.sub(r"\bNobel(?: \w+)? Prize\b|\bNobel\b", ";", query))]
    for r, fields, sc in zip(rows, docs, bm25(q, docs)):
        have = {w for ws, _ in fields for w in ws}
        hits, unsaid = {w for w in q if w in have}, set()
        for name in named:  # "green" in a citation says nothing about the Green Belt Movement
            if len(name) > 1 and not name <= have and not name & set(fields[0][0]):
                hits -= name - set(fields[1][0])  # though "Green Belt Movement Kenya" does name her country
                unsaid |= name
        telling = {w for ws, _ in fields[:3] for w in ws} & hits
        about = {w for ws, _ in (fields[0], fields[2]) for w in ws}
        if telling and not telling & about and len(hits) < .6 * len(set(q) - (unsaid - hits)):
            continue  # born in the right town, but nothing says it was for the work the question describes
        if telling:
            sc *= .3 + len(hits) / len(set(q))
            sc *= 3 if r[1] in years or earliest and r[1] == start else 1
            scored.append((sc, -r[1], r))
    scored.sort(key=lambda x: x[:2], reverse=True)  # of two prizes that fit equally well, the earlier one
    if re.search(r"\b(?:first|earliest)\b", query, re.I) and scored:  # "its first prize": the earliest of the same laureate
        top = scored[0][2][2]
        scored = sorted((x for x in scored if x[2][2] == top), key=lambda x: x[2][1]) + [x for x in scored if x[2][2] != top]
        scored[0] = (max(x[0] for x in scored), *scored[0][1:])
    return [r for sc, _, r in scored if sc >= .5 * scored[0][0]][:most]


async def laureates(client, query):
    if not re.search(r"\bNobel\b", query):
        return []
    return [{"url": u, "title": f"{name}, Nobel Prize {year}, facts", "snippet": "", "own": "nobelprize.org", "prize": n} for n, (_, year, name, u, _) in enumerate(pick(await load(client), query))]
