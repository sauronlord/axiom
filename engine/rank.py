"""Scores text against a question, and pages against each other."""
import math
import re
from collections import Counter
from urllib.parse import urlsplit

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


def rank_slices(page, query):
    q = words(query)
    body = [words(s.content) for s in page.slices]
    scores = bm25(q, [[(words(s.title), 3), (b, 1)] for s, b in zip(page.slices, body)])
    qs = set(q) or {""}
    out = []
    for s, b, sc in zip(page.slices, body, scores):
        cover = len(qs & set(b + words(s.title))) / len(qs)
        low = .4 if s.title in ("Navigation", "Footer", "Sidebar") or len(b) < 4 else 1
        out.append((sc * (.5 + cover) * low, s))
    return sorted(out, key=lambda x: -x[0])  # stable, so ties keep page order


def best_sentence(page, query):
    q, best, top = set(words(query)), "", 0
    for _, s in rank_slices(page, query)[:4]:
        if s.kind == "table":
            continue
        for t in re.split(r"(?<=[.!?])\s+|\n", s.content):
            if 20 <= len(t) <= 400:
                hit = len(q & set(words(t))) + (.3 if re.search(r"\d", t) else 0)
                if hit > top:
                    best, top = t, hit
    return best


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
