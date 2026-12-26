"""Scores text against a question, and pages against each other."""
import math
import re
from collections import Counter
from urllib.parse import urlsplit

from .page import CAPTION, Slice, sentences, squash

STOP = set("a an the of to in on for and or is are was were be been do does did how what which who when where why can could should "
           "would will i we you my our your it its this that these those with from by at as if there here has have had about into than then s t".split())
# What each line of work tends to need. Matched against the words in the role.
ROLES = [
    (r"financ|account|procure|buyer|purchas|budget|cfo|sales", "price pricing cost fee charge billing billed plan invoice month minimum contract discount included usd"),
    (r"engineer|develop|program|devops|sre|architect|technical", "api limit memory cpu runtime configuration reference request latency timeout documentation code error version"),
    (r"secur|privacy|complian|risk|audit|ciso", "security isolation sandbox vulnerability patch encryption breach incident compliance certification threat access data"),
    (r"legal|law|counsel|paralegal", "law statute regulation court case liability section act ruling clause terms"),
    (r"official|government|council|regulat|public|inspector", "permit licence regulation requirement guidance public health community code council programme"),
    (r"market|communicat|brand", "audience campaign customer story positioning brand competitor"),
    (r"doctor|nurse|clinic|medic|health", "clinical dose patient treatment guideline evidence safety"),
    (r"disaster|relief|emergency|humanitarian", "emergency disaster relief deploy shelter feeding meals response field logistics"),
    (r"event|festival|planner|organi[sz]er", "event festival vendor hire rental booking crowd catering site power capacity"),
    (r"teach|educat|cook|course|train|community", "course class lesson teaching learn training curriculum students community kitchen equipment"),
    (r"research|scien|academ|analyst", "study data method results sample evidence paper analysis"),
    (r"founder|executive|ceo|manager|leader", "strategy revenue growth headcount team cost summary"),
]


def stem(w):
    for s in ("ations", "ation", "ings", "ing", "ies", "ied", "ers", "ed", "es", "er", "ly", "s"):
        if w.endswith(s) and len(w) - len(s) >= 3:
            w = w[:-len(s)]
            break
    return w[:-1] if len(w) > 4 and w[-1] in "ey" else w


def words(text):
    text = text.lower()
    whole = re.findall(r"[a-z0-9]+(?:_[a-z0-9]+)+", text)  # keep names like max_wait whole as well as in parts
    return [stem(w) for w in re.findall(r"[a-z0-9]+(?:[.\-][0-9]+)*", text) if w not in STOP] + whole


def role_words(role):
    if not role:
        return []
    out = words(role)
    for pat, extra in ROLES:
        if re.search(r"\b(?:" + pat + ")", role, re.I):
            out += words(extra)
    return out


def bm25(query, docs):
    """Scores docs, each a list of (words, weight) fields, for the words of a query."""
    q = set(query)
    bags, sizes = [], []
    for fields in docs:
        c = Counter()
        n = 0
        for ws, weight in fields:
            n += len(ws)
            for w in ws:
                if w in q:
                    c[w] += weight
        bags.append(c); sizes.append(n)
    avg = (sum(sizes) / len(sizes) if sizes else 0) or 1
    df = Counter(w for b in bags for w in b)
    idf = {w: math.log(1 + (len(docs) - n + .5) / (n + .5)) + .1 for w, n in df.items()}
    return [sum(idf[w] * f * 2.2 / (f + 1.2 * (.25 + .75 * size / avg)) for w, f in b.items()) for b, size in zip(bags, sizes)]


MINOR = {"Navigation", "Footer", "Sidebar"}
SOURCES = re.compile(r"\b(?:references|citations|notes|footnotes|bibliography|external links|see also|further reading)\b(?: \(|$)", re.I)
ASKS_NUMBER = re.compile(r"\b(?:how (?:many|much|long|far|old|big|fast|often)|when|date|limit|max\w*|min\w*|price|cost|fee|rate|number|size|population|default|percent\w*|score)\b", re.I)


# Words that describe the question, not the subject.
ASKING = set(words("definition define meaning mean explain describe tell find list exact exactly sentence answer say state statement according please give show whether"))
NUM = re.compile(r"\d[\d,.]*")
YEAR = re.compile(r"(?:1[5-9]|20)\d\d$")


def units(s):
    """The smallest pieces worth quoting: rows of a table, or sentences."""
    if s.kind == "table":
        lines = s.content.split("\n")
        cut = next((i for i, x in enumerate(lines) if re.fullmatch(r"\|(?: --- \|)+", x)), 0) + 1
        return lines[:cut], lines[cut:]
    if s.kind == "chart":
        return [], []
    return [], [t for line in s.content.split("\n") for t in ([line] if line.startswith("|") else sentences(line))]


def weigh(s):
    return .15 if s.title in MINOR else .35 if SOURCES.search(s.title) else 1


def score_units(page, query):
    """[(score, slice, unit number)] for every unit that shares a word with the query."""
    q = [w for w in words(query) if w not in ASKING] or words(query)
    qs, digits = set(q), bool(ASKS_NUMBER.search(query))
    pairs = set(zip(q, q[1:]))
    given = {x.strip(".,") for x in NUM.findall(query)}
    by_year = any(YEAR.match(x) for x in given)
    rows, docs = [], []
    for s in page.slices:
        head, body = units(s)
        title = words(s.title + " " + " ".join(head))
        for i, u in enumerate(body):
            if u.startswith("|") and s.kind != "table":
                continue  # the same row is offered from the table's own slice
            ws = words(u)
            if qs & set(ws):
                rows.append((s, i, u, ws, title)); docs.append([(ws, 1), (title, .5)])
    out = []
    for (s, i, u, ws, title), sc in zip(rows, bm25(q, docs)):
        cover = (len(qs & set(ws)) + .8 * len(qs & set(title) - set(ws))) / len(qs)
        sc *= (.3 + cover) * weigh(s)
        if pairs:
            sc *= 1 + .5 * len(pairs & set(zip(ws, ws[1:]))) / len(pairs)
        if digits:  # the answer is a number that the question did not already contain
            new = {x.strip(".,") for x in NUM.findall(re.sub(r"\[\d+\]", "", u))} - given
            sc *= 1.3 if any(not (by_year and YEAR.match(x)) for x in new) else .45
        if u.startswith("[Image:") or CAPTION.match(u) and s.kind != "table":
            sc *= .5  # captions repeat the question's words without answering it
        if s.kind == "table":  # a row whose own label is in the question, like a country or a year
            labels = [set(words(c)) for c in u.strip("| ").split(" | ")[:3]]
            if any(c and c <= qs for c in labels):
                sc *= 2
        if len(ws) < 3 and s.kind != "table" or u.startswith("- ↑"):
            sc *= .4
        out.append((sc, s, i))
    return sorted(out, key=lambda x: -x[0])


def rank_all(page, query):
    """Ranks whole slices and single units together, since each says something about the other."""
    q = words(query)
    qs = set(q) or {""}
    body = [words(s.content) for s in page.slices]
    whole = bm25(q, [[(words(s.title), 5), (b, 1)] for s, b in zip(page.slices, body)])
    whole = [sc * (.5 + len(qs & set(b + words(s.title))) / len(qs)) * weigh(s) * (.4 if len(b) < 4 else 1)
             for s, b, sc in zip(page.slices, body, whole)]
    top = max(whole, default=0) or 1
    whole = {s.slice_id: w / top for s, w in zip(page.slices, whole)}
    # A sentence counts for more inside a section about the same subject.
    scored = sorted(((sc * (.4 + .6 * whole[s.slice_id]), s, i) for sc, s, i in score_units(page, query)), key=lambda x: -x[0])
    best = {}
    for sc, s, _ in scored:
        best.setdefault(s.slice_id, sc)
    top = max(best.values(), default=0) or 1
    # A long table with one perfect row should beat a paragraph that is vaguely on topic.
    out = [(whole[s.slice_id] + best.get(s.slice_id, 0) / top, s) for s in page.slices]
    return sorted(out, key=lambda x: -x[0]), scored  # stable, so ties keep page order


def cut(s, first, last=None, picks=None):
    """Part of a slice, word for word. Its id alone is enough to find it again."""
    head, body = units(s)
    if picks is not None:
        return Slice(f"{s.slice_id}~{'.'.join(map(str, picks))}", s.kind, s.title, "\n".join(head + [body[i] for i in picks]))
    text, line_of = "", [n for n, line in enumerate(s.content.split("\n")) for _ in ([line] if line.startswith("|") else sentences(line))]
    for i in range(first, last + 1):
        text += ("" if not text else " " if line_of[i] == line_of[i - 1] else "\n") + body[i]
    return Slice(f"{s.slice_id}~{first}-{last}", s.kind, s.title, text)


def short_name(title, most=60):
    if len(title) <= most:
        return title
    last = title.rsplit(" > ", 1)[-1]
    return last if len(last) <= most else last[:most - 3].rsplit(" ", 1)[0] + "..."


def passages(page, query, scored, most=2):
    out, used = [], set()
    top = scored[0][0] if scored else 0
    for sc, s, i in scored:
        if len(out) == most or sc < .45 * top:
            break
        if s.tokens < 60 or (s.slice_id, i) in used:
            continue
        body = units(s)[1]
        if s.kind == "table":
            picks = sorted([i for x, t, i in scored if t is s and x >= .6 * sc][:5])
            p = cut(s, 0, picks=picks)
            name = squash(body[i].strip("| ").replace(" | ", ", "))
            used |= {(s.slice_id, n) for n in range(len(body))}  # one entry per table
        else:
            a, b = max(0, i - 1), min(len(body) - 1, i + 1)
            p, name = cut(s, a, b), body[i]
            used |= {(s.slice_id, n) for n in range(a, b + 1)}
        if p.tokens < .8 * s.tokens:
            name = name if len(name) <= 170 else name[:167] + "..."
            p.title = f"Exact match: {name} [{short_name(s.title)}]"
            out.append(p)
    return out


def outline(page, query, most):
    ranked, scored = rank_all(page, query)
    order = [s for _, s in ranked]
    for n, p in enumerate(passages(page, query, scored)):
        order.insert(2 * n, p)  # quote, best section, second quote, next section
    return [{"slice_id": s.slice_id, "kind": s.kind, "title": s.title, "tokens": s.tokens}
            for s in order[:most]]


def get_slice(page, slice_id):
    base, mark, part = slice_id.partition("~")
    s = next((s for s in page.slices if s.slice_id == base), None)
    if not s or not mark:
        return s
    n = len(units(s)[1])
    if s.kind == "table" and re.fullmatch(r"\d{1,6}(?:\.\d{1,6}){0,9}", part):
        picks = [int(x) for x in part.split(".")]
        return cut(s, 0, picks=picks) if max(picks) < n else None
    if s.kind == "section" and re.fullmatch(r"\d{1,6}-\d{1,6}", part):
        a, b = map(int, part.split("-"))
        return cut(s, a, b) if a <= b < n else None
    return None


def best_sentence(page, query):
    """The line shown as the reason for a search result."""
    for _, s, i in rank_all(page, query)[1][:20]:
        u = units(s)[1][i]
        if s.kind != "table" and 20 <= len(u) <= 400:
            return u
    return ""


def trust(page):
    host = urlsplit(page.url).hostname or ""
    s, t = page.signals, .55
    if re.search(r"\.(?:gov|mil|edu|int)$|\.(?:gov|ac|gob|gouv|nic|edu)\.[a-z]{2}$", host):
        t += .3
    elif re.match(r"(?:docs?|developers?|support|help|status|learn)\.", host) or re.search(r"/docs?/", page.url):
        t += .15
    if s.get("author"):
        t += .03
    if page.date:
        t += .04
    t += min(.12, .05 * s.get("tested", 0))
    t -= min(.3, .1 * s.get("affiliate", 0))
    t -= min(.15, .05 * s.get("user", 0))
    codes = {w["code"] for w in page.warnings}
    if "injection" in codes:
        t -= .35
    if "outdated" in codes:
        t -= .25
    if codes & {"login_required", "partial"}:
        t -= .1
    return round(max(0, min(1, t)), 2)
