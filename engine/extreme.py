"""Answers "which state has the most people" from a table: finds the column, compares the numbers, returns the row."""
import re

from .page import YEAR
from .rank import NUM, units, words

HIGH = "most largest biggest highest greatest maximum max longest tallest heaviest deepest fastest richest hottest busiest newest latest youngest strongest".split()
LOW = "least smallest lowest fewest minimum min shortest lightest cheapest shallowest slowest poorest coldest oldest earliest".split()
SUPER = re.compile(r"\b(?:(second|third|fourth|fifth|2nd|3rd|4th|5th)[ -])?(" + "|".join(HIGH + LOW) + r")\b(?: (expensive|populous|populated|common|valuable))?", re.I)
PLACE = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5}
# What a word measures when the question names no measure
NATURAL = {"largest": "area size population", "biggest": "area size population", "greatest": "area size", "smallest": "area size population", "highest": "height elevation", "lowest": "elevation height", "tallest": "height",
           "longest": "length", "shortest": "length height", "heaviest": "mass weight", "lightest": "mass weight", "deepest": "depth", "shallowest": "depth", "fastest": "speed", "slowest": "speed", "cheapest": "price cost", "expensive": "price cost",
           "populous": "population", "populated": "population", "richest": "wealth gdp income", "poorest": "gdp income", "hottest": "temperature", "coldest": "temperature", "valuable": "value"}
DATES = {"oldest", "earliest", "newest", "latest", "youngest"}
DATED = set(words("opened opening founded established inaugurated year built completed date born released release"))
MANY = {"thousand": 1e3, "lakh": 1e5, "million": 1e6, "mn": 1e6, "crore": 1e7, "billion": 1e9, "bn": 1e9, "trillion": 1e12, "tn": 1e12}
PLAIN = set(words("world earth globe list all country's there which what who where has have had is are the by terms overall currently in"))
RANK = set(words("rank no number ref references image map notes ed code iso"))
LABELS = set(words("name names title item"))  # says nothing about what the rows are
KIN = {"country": "nation team", "nation": "country team", "team": "club side country", "city": "town", "person": "name player", "movie": "film title", "film": "movie title", "company": "name firm"}
TOTAL = re.compile(r"\W*(?:grand )?(?:total|world|earth|global|sum|average|mean|median|overall|all|combined)\b", re.I)
REFS = re.compile(r"\[[^\]]{0,12}\]")


def split_row(line):
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def amount(cell, dated=False):
    """The number a cell opens with: 1.4 billion, 8,849 metres, $5, −3."""
    cell = REFS.sub("", cell).replace("−", "-").replace("\u202f", ",").strip()
    if dated:
        m = re.search(r"\b(?:1[5-9]|20)\d\d\b", cell)
        return float(m.group()) if m else None
    m = re.match(r"[^\d]{0,8}?(-?)" + NUM.pattern.replace(r"\d[", r"(\d[") + r")\s*([A-Za-z]+)?", cell)
    if not m:
        return None
    try:
        n = float(m[2].replace(",", "").rstrip("."))
    except ValueError:
        return None
    unit = (m[3] or "").lower()
    if re.match(r"[$€£¥\s]*\(\s*[$€£¥]?\s*[\d.,]+\s*%?\s*\)", cell):
        n = -abs(n)
    if unit in ("k", "m", "b") and re.match(r"\W*[$€£₹¥]", cell):  # "$5m" is money, "5 m" is a length
        return n * {"k": 1e3, "m": 1e6, "b": 1e9}[unit]
    return (-n if m[1] else n) * MANY.get(unit, 1)


def thing(after):
    """What is compared: "trench" in "deepest ocean trench in the world"."""
    run = []
    for w in after:
        if w in "in of by on at to for from with that who which ever is are has have was were and or name right now currently today".split():
            break
        run.append(w)
    return next((w for w in reversed(run) if words(w)), "")


def asked(query):
    """(direction, place, superlative, noun it describes) or None."""
    q = query.lower()
    m = SUPER.search(q)
    if not m or re.search(r"\bat (?:most|least)\b|\bhow (?:many|much|tall|long|old|far|big|deep|high)\b|^when\b|\bmost recent", q):
        return None
    if m[2] in ("max", "min", "maximum", "minimum"):
        return None  # "maximum upload size" asks for a limit, not for a winner
    word = m[3] if m[3] in ("expensive", "populous", "populated", "valuable") else m[2]
    after = re.findall(r"[a-z]+", q[m.end():])
    noun = re.search(r"\b(?:which|what) (?!is\b|are\b|was\b|has\b|the\b)([a-z]+)", q)
    noun = noun[1] if noun else thing(after) if m[2] not in ("most", "least", "fewest") or m[3] else ""
    return (max if m[2] in HIGH else min), PLACE.get(m[1], 1), word, noun, m.group()


def extreme(page, query, like=None):
    """The winning row of the table that holds the answer: {slice, at, name, by, value, of} or None."""
    ask = asked(query)
    if not ask:
        return None
    pick, place, word, noun, phrase = ask
    like = like or {}
    noun_w = set(words(noun + " " + KIN.get(noun, "")))
    rest = [w for w in dict.fromkeys(words(query.lower().replace(phrase, " "))) if w not in noun_w and w not in PLAIN]
    around = set(words(page.title + " " + re.sub(r"[/_\-.]", " ", page.url)))
    best = None
    for s in page.slices:
        if s.kind != "table":
            continue
        head, body = units(s)
        heads = [x for x in head if x.startswith("|") and not re.fullmatch(r"\|(?: --- \|)+", x)]
        if not heads:
            continue
        cols, rows, start = split_row(heads[-1]), [split_row(b) for b in body], 0
        across = len(body) < 4 and len(cols) > 4  # the names run along the top: | Planets | Earth | Mars | ...
        if across:
            grid = [cols] + [x for x in rows if len(x) == len(cols)]
            cols, *rows = [list(x) for x in zip(*grid)]
        if len(rows) > 3 and len(rows[0]) == len(cols) and (REFS.sub("", rows[0][0]).strip() == REFS.sub("", cols[0]).strip() != "" or sum(a == b for a, b in zip(rows[0], cols)) >= max(1, .3 * len(cols))) and not any(re.fullmatch(r"[\d,.]{4,}", x) for x in rows[0]):  # a second line of headings
            cols, start = [a if a == b else f"{a} {b}" for a, b in zip(cols, rows[0])], 1
        rows = [(i, r) for i, r in enumerate(rows) if i >= start and len(r) == len(cols)]
        if set(words(cols[0])) & RANK or not cols[0] or cols[0] == "#":  # a row without a rank is a total, not a contender
            ranked = [(i, r) for i, r in rows if re.search(r"\d", r[0])]
            rows = ranked if len(ranked) >= .6 * len(rows) else rows
        if len(rows) < 4:
            continue
        named = [set(words(REFS.sub("", c))) for c in cols]
        dated = word in DATES
        numbers = {}
        for c in range(len(cols)):
            if "rank" in named[c] or named[c] and named[c] <= RANK:
                continue
            got = {i: n for i, r in rows if (n := amount(r[c], dated)) is not None}
            blank = sum(not re.search(r"\w", REFS.sub("", r[c])) for _, r in rows)  # a dash where there is nothing to count
            if len(got) >= max(3, .6 * (len(rows) - blank)) and (dated or not all(YEAR.match(str(int(n))) for n in got.values())):
                numbers[c] = got
        texts = [c for c in range(len(cols)) if c not in numbers and not (named[c] and named[c] <= RANK) and sum(bool(re.search(r"[^\W\d_]{2}", r[c])) for _, r in rows) >= .7 * len(rows)]
        if not numbers or not texts:
            continue
        label = next((c for want in (set(words(noun)), noun_w) for c in texts if named[c] & want and len(named[c]) < 4), texts[0])
        own = named[label] | (set(words(s.title)) | around if not named[label] - LABELS else set())
        if noun_w and not noun_w & (named[label] | set(words(s.title)) | around):
            continue
        fit = 3 - min(1, .5 * len(named[label] - noun_w)) if noun_w & named[label] else 1 if noun_w & own else -2 if noun_w else 0
        # the measure: named in the question, or the natural one for this superlative
        hits = {c: sum(bool(({w} | like.get(w, set())) & named[c]) for w in rest) + .5 * sum(w in named[c] for w in rest) for c in numbers}
        c = max(hits, key=lambda c: (hits[c], -c))
        if hits[c]:
            used = {w for w in rest if ({w} | like.get(w, set())) & named[c]}
        else:
            used = set()
            c = next((c for m in (words(NATURAL.get(word, "")) if not dated else sorted(DATED)) for c in numbers if m in named[c]), None)
            if c is None:
                continue
        # Every other word must describe this table, or choose among its rows ("in Africa")
        about = around | set(words(s.title)) | set().union(*named)
        left = [w for w in rest if w not in used and not ({w} | like.get(w, set())) & about]
        pool = [(i, r) for i, r in rows if i in numbers[c] and not TOTAL.match(r[label]) and REFS.sub("", r[label]).strip()]
        for w in left:
            pool = [(i, r) for i, r in pool if any(w in words(x) for x in r)]
        if left and len(pool) < 2 or len(pool) < place:
            continue
        values = sorted(((numbers[c][i], i, r) for i, r in pool), key=lambda x: x[0], reverse=pick is max)
        if len(values) > 3 and pick is max and values[0][0] > .98 * sum(v[0] for v in values[1:]) and values[0][0] < 1.02 * sum(v[0] for v in values[1:]):
            values = values[1:]  # an unnamed total
        n, i, r = values[place - 1]
        score = fit + 2 * hits[c] + min(2, len(pool) / 30)
        if best is None or score > best[0]:
            best = (score, {"slice": s, "at": max(0, next((k for k, x in enumerate(body) if split_row(x)[0] == cols[c]), 0)) if across else i, "name": re.sub(r"\s+", " ", REFS.sub("", r[label])).strip(), "by": REFS.sub("", cols[c]).strip(), "value": REFS.sub("", r[c]).strip(), "of": len(pool), "place": place, "high": pick is max})
    return best[1] if best else None


def explain(e):
    rank = "" if e["place"] == 1 else ["", "", "second ", "third ", "fourth ", "fifth "][e["place"]]
    return f"{(rank + ('highest' if e['high'] else 'lowest')).capitalize()} of {e['of']} rows by “{e['by']}”: {e['value']}."
