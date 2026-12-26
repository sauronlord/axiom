"""Answers a question with no link: finds sources, reads the best few together and picks the line they support."""
import asyncio
import datetime as dt
import json
import math
import re
from collections import Counter
from urllib.parse import urlsplit

from .page import YEAR, tokens
from .rank import ASKING, ASKS_NUMBER, NUM, PRONOUN, STOP, cut, get_slice, missing_names, outline, score_units, units, words
from .search import find

SOURCES = 6        # opened and compared for one question
FIND_SECONDS = 5   # a person is waiting, so slow sites are left out sooner than for an agent
ENOUGH = .5        # below this much of the question covered, saying "not found" is the honest answer
VAGUE = set(words("many much per make made get have has use used uses can need take current currently now today without mean means work works"))
# Sentences that announce an answer instead of giving it
TEASER = re.compile(r"\b(?:we(?:'ll| will)? (?:cover|explain|show|explore|discuss|look at)|learn (?:what|how|about|more)|read (?:more|on|also)|also read|keep reading|here's how|in this (?:article|guide|post|lesson|section)|this (?:article|guide|post|page) (?:is|covers|explains)|after (?:studying|reading) this|find out)\b", re.I)
EXAMPLE = re.compile(r"\b(?:in (?:the following|this|our) example|for example|e\.g\.|suppose|let's say)", re.I)
COMMAND = re.compile(r"`[^`]+`|\b[a-z]+ (?:[a-z]+ )?--?[a-z][\w-]*|\bHEAD\b")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
# What people ask against what pages write
SAME = {"tall": "height high", "old": "age", "cost": "price fee", "price": "cost", "fee": "cost price", "deep": "depth", "long": "length duration",
        "far": "distance", "big": "size area", "heavy": "weight mass", "wrote": "author written writer", "invented": "inventor", "phone": "telephone contact",
        "die": "death died", "born": "birth", "won": "winner win", "max": "maximum", "min": "minimum", "salary": "pay", "founded": "founder established"}


def expects(query):
    """The kind of thing an answer must hold: date, person, place, number or None."""
    q = query.lower().strip()
    if re.match(r"when\b", q) or re.search(r"\b(?:what|which) (?:year|date|day|month)\b", q):
        return "date"
    if re.match(r"who(?:se)?\b", q):
        return "person"
    if re.match(r"where\b", q) or re.search(r"\b(?:capital|headquarters) of\b", q):
        return "place"
    if re.match(r"(?:which|what)\b.*\b(?:\w{2,}est|most|first)\b", q) and not ASKS_NUMBER.search(q):
        return "name"
    if re.match(r"how (?:do|to|can|should) (?:i |you |we )?", q) and not re.search(r"\bhow (?:many|much|long)\b", q):
        return "way"
    if re.match(r"(?:how (?:do|to|can|does|did|is|are|should)|why|is|are|does|do|can|should)\b", q) and not re.search(r"\bhow (?:many|much|long)\b", q):
        return None
    return "number" if ASKS_NUMBER.search(q) or re.search(r"\bhow (?:tall|deep|heavy|wide|high)\b|\bpoint of\b|\bport\b|\bcode\b", q) else None


def not_yet(query):
    """The year, when a question asks about the past but names a year still to come."""
    ahead = [y for y in re.findall(r"\b(?:20|21)\d\d\b", query) if int(y) > dt.date.today().year]
    return ahead[0] if ahead and re.search(r"\b(?:won|did|was|were|happened|died|scored|became|got|lost)\b", query, re.I) else None


def rival(line, query):
    """True when a figure follows a similar name that was not asked about, like YouTube Premium for Spotify Premium."""
    asked = set(words(query))
    for m in re.finditer(r"\b[^\W\d_a-z][\w]*(?: [^\W\d_a-z][\w]*)+", line):
        run = [w for x in m.group().split() if x.lower() not in STOP and (w := (words(x) or [""])[0])]
        owner = re.search(r"(\w+)(?:['’]s)? $", line[:m.start()])
        if owner and set(words(owner[1])) & asked:
            continue  # "GitHub's REST API" is still the GitHub API
        if m.start() and set(run) & asked and run[0] not in asked and NUM.search(line, m.end()) and not NUM.search(line, 0, m.start()):
            return True
    return False


def second_best(line, query):
    """True for "the second longest river" when the question asks for the longest."""
    low, best = line.lower(), re.findall(r"\b(\w{2,}est|most|first)\b", query.lower())
    return any(re.search(rf"\b(?:second|third|fourth|fifth|2nd|3rd|4th|5th)[ -]{w}\b", low) and not re.search(rf"\b(?:second|2nd|third|3rd)\b", query.lower()) for w in best)


def plain_number(x):
    try:
        return float(x.replace(",", "").rstrip("."))
    except ValueError:
        return None


def facts(kind, line, query):
    """What this line says that the question did not: numbers, a date, or names."""
    line = re.sub(r"\[ ?\w{1,4} ?\]", "", line)
    given = {plain_number(x) for x in NUM.findall(query)}
    if kind in ("number", "date"):
        nums = {n for x in NUM.findall(line) if (n := plain_number(x)) is not None} - given
        if kind == "date":
            return {n for n in nums if YEAR.match(str(int(n)))} | set(re.findall(rf"\b(?:\d{{1,2}} {MONTH}|{MONTH} \d{{1,2}})\b", line.lower()))
        return {n for n in nums if not YEAR.match(str(int(n)))} or nums  # a year beside the figure is not the figure
    asked = set(words(query))
    if kind == "way":
        return {x.strip("`") for x in COMMAND.findall(line)}
    if kind in ("person", "place", "name"):
        return {w.lower() for w in re.findall(r"\b[^\W\d_a-z][^\W\d_]{2,}", line) if not set(words(w)) <= asked and w.lower() not in STOP}
    return {w for w in words(line) if w not in asked and len(w) > 2}


def shared(a, b):
    """Facts two lines have in common. 8,849 and 8,848.86 are the same height."""
    return {x for x in a for y in b if x == y or isinstance(x, float) and isinstance(y, float) and min(x, y) > 100 and not YEAR.match(str(int(x))) and abs(x - y) <= .001 * max(x, y)}


class Question:
    def __init__(self, query):
        self.text, self.kind = query, expects(query)
        self.words = list(dict.fromkeys(w for w in words(query) if w not in ASKING and w not in VAGUE)) or words(query)
        self.like = {w: {w} | {s for k, v in SAME.items() if w in words(k) for s in words(v)} for w in self.words}
        for x in re.findall(r"\b(?:without|not) (?:an? |any )?(\w{4,})", query.lower()):  # "without authentication" is written "unauthenticated"
            for w in words(x):
                self.like.get(w, set()).update({"un" + w, "non" + w})


def candidates(page, q, most=6):
    """The lines of one page that fit the question best, with the line that answers a question written on the page."""
    out, seen = [], set()
    for sc, s, i in score_units(page, q.text)[:most * 3]:
        body = units(s)[1]
        asked = body[i] if body[i].rstrip().endswith("?") else ""
        if asked and i + 1 < len(body):
            i += 1
        elif asked:
            continue
        if (s.slice_id, i) in seen or s.title == "Navigation":
            continue
        seen.add((s.slice_id, i))
        out.append({"slice": s, "at": i, "line": body[i], "local": sc, "near": f"{asked} {s.title} {units(s)[0][0] if s.kind == 'table' and units(s)[0] else ''}", "page": page.title})
        if len(out) == most:
            break
    top = max((c["local"] for c in out), default=0) or 1
    for c in out:
        c["local"] /= top
    return out


def weigh_up(q, sources):
    """Scores every candidate line on every source together, best first."""
    pool = [c for s in sources for c in s["lines"]]
    df = Counter(w for c in pool for w in {w for w in q.words if q.like[w] & set(words(c["line"] + " " + c["near"] + " " + c["page"]))})
    value = {w: min(2.5, math.log(1 + (len(pool) + 1) / (df[w] + .5)) + .5) for w in q.words}  # a word nobody uses must not decide alone
    total = sum(value.values()) or 1
    for s in sources:
        for c in s["lines"]:
            own, near, title = set(words(c["line"])), set(words(c["near"])), set(words(c["page"]))
            hit = lambda w: 1 if q.like[w] & own else .65 if q.like[w] & near else .5 if q.like[w] & title else 0
            c["cover"] = sum(value[w] * hit(w) for w in q.words) / total
            c["facts"] = facts(q.kind, c["line"], q.text)
            c["fits"] = q.kind in (None, "way") or bool(c["facts"])
    for s in sources:
        s["lines"].sort(key=lambda c: -c["cover"] * (.5 + .5 * c["local"]) * (1 if c["fits"] else .3))
    for s in sources:
        for c in s["lines"]:
            # Each other site has one vote, worth more when its own line fits the question well.
            # Counted for one fact at a time, or a line full of numbers would always find company.
            hosts = {o["host"] for o in sources} - {s["host"]}
            votes = {f: dict.fromkeys(hosts, 0) for f in c["facts"]}
            for f, got in votes.items():
                for o in sources:
                    if o["host"] in hosts:
                        got[o["host"]] = max([got[o["host"]], *(d["cover"] ** 3 for d in o["lines"][:4] if shared({f}, d["facts"]))])
            c["backed"] = max((sum(got.values()) / len(hosts) for got in votes.values()), default=0) if hosts else 0
            length = len(c["line"].split())
            c["score"] = c["cover"] ** 1.5 * (.5 + .5 * c["local"]) * (1 if c["fits"] else .3) * (.6 + .4 * s["trust"]) * (1 + .6 * c["backed"]) \
                * (1 - .04 * s["rank"]) \
                * (.35 if length > 120 else .7 if length > 60 or length < 3 and c["slice"].kind != "table" else 1) \
                * (.45 if TEASER.search(c["line"]) else 1) * (.4 if second_best(c["line"], q.text) else 1) * (.6 if q.kind == "number" and rival(c["line"], q.text) else 1) * (.6 if q.kind and EXAMPLE.search(c["line"]) else 1) * (.85 if PRONOUN.match(c["line"]) else 1) * (1.2 if q.kind == "way" and c["facts"] else 1)
        s["lines"].sort(key=lambda c: -c["score"])
    return sorted((s for s in sources if s["lines"]), key=lambda s: -s["lines"][0]["score"])


def piece(c):
    """The part an agent would open for this line: the row, or the sentence with its neighbours."""
    s, i = c["slice"], c["at"]
    if s.kind == "table":
        return cut(s, 0, picks=[i])
    return s if s.tokens < 60 else cut(s, max(0, i - 1), min(len(units(s)[1]) - 1, i + 1))


async def ask(fetcher, query, tell, seconds=FIND_SECONDS):
    """Returns (best source or None, all sources, token counts). `tell` hears about each step as it happens."""
    results = await find(fetcher, query, seconds=seconds, tell=tell)
    read, picked = 0, []
    q = Question(query)

    async def study(rank, r):
        try:
            page = await asyncio.wait_for(fetcher.page(r["url"]), 4)  # read moments ago, so nearly always at hand
        except Exception:
            return None
        parts = await asyncio.to_thread(outline, page, query, 40)
        lines = [] if missing_names(page, query) else await asyncio.to_thread(candidates, page, q)
        return {"rank": rank, "url": page.url, "host": (urlsplit(page.url).hostname or "").removeprefix("www."), "title": r["title"], "date": page.date, "trust": r["trust"],
                "page": page, "lines": lines, "outline_tokens": tokens(json.dumps([{"slice_id": s["slice_id"], "kind": s["kind"], "title": s["title"], "tokens": s["tokens"]} for s in parts]))}

    seen, chosen = Counter(), []
    for r in results:  # no site gets more than two places
        host = urlsplit(r["url"]).hostname
        seen[host] += 1
        if seen[host] < 3 and len(chosen) < SOURCES:
            chosen.append(r)
    if chosen:
        tell("compare", len(chosen))
        picked = [s for s in await asyncio.gather(*(study(n, r) for n, r in enumerate(chosen))) if s]
    ranked = weigh_up(q, picked)
    best = ranked[0] if ranked else None
    if best and (best["lines"][0]["cover"] < ENOUGH or not best["lines"][0]["fits"] or not_yet(query)):
        best = None
    said = best["lines"][0]["facts"] if best else set()
    opened = 0
    for s in ranked:
        # A source agrees when any of its strong lines gives the same fact, and that is then the line to show.
        same = next((c for c in s["lines"][:4] if q.kind and c["cover"] >= ENOUGH and shared(said, c["facts"])), None) if s is not best else None
        c = same or s["lines"][0]
        s["open"] = piece(c)
        s["line"], s["cover"] = c["line"], c["cover"]
        opened += s["open"].tokens
        s["verdict"] = "answer" if s is best else "agrees" if same else "other" if best and q.kind and c["fits"] and c["cover"] >= .75 else "related"
    rest = [s for s in picked if not s["lines"]]
    for s in rest:
        s["line"], s["verdict"], s["open"] = "", "silent", None
    read = tokens(json.dumps(results)) + sum(s["outline_tokens"] for s in picked) + opened
    return best, ranked + rest, {"full": sum(tokens(s["page"].raw) for s in picked), "read": read, "kind": q.kind}
