"""Scores text against a question, and pages against each other."""
import math
import re
import unicodedata
from functools import lru_cache
from collections import Counter
from urllib.parse import urlsplit

from .facts import asked_kinds, key_lines, opening, subject
from .page import CAPTION, DATE, YEAR, Slice, parse_date, sentences, squash, tokens

STOP = set("a an the of to in on for and or is are was were be been do does did how what which who when where why can could should "
           "would will i we you my our your it its this that these those with from by at as if there here has have had about into than then s t".split())
# What each line of work tends to need. Matched against the words in the role.
ROLES = [
    (r"financ|account|procure|buyer|purchas|budget|cfo|sales", "pricing free tier price cost included month requests plan fee charge billing billed invoice minimum contract discount usd"),
    (r"engineer|develop|program|devops|sre|architect|technical", "limits quotas maximum memory timeout size configuration cpu request reference api documentation runtime latency code error version"),
    (r"secur|privacy|complian|risk|audit|ciso", "security compliance encryption data protection isolation at rest key certification sandbox vulnerability patch breach incident certification threat access"),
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


@lru_cache(100_000)
def stem(w):
    if len(w) == 5 and w.endswith("es") and w[2] not in "sxzh":
        return w[:-1]  # lakes, pages and bytes match lake, page and byte
    if len(w) == 6 and w.endswith("ies"):
        return w[:-3] + "y"  # cities, city
    for s in ("ations", "ation", "ings", "ing", "ies", "ied", "ers", "ed", "es", "er", "ly", "s"):
        if w.endswith(s) and len(w) - len(s) >= 3:
            w = w[:-len(s)]
            break
    return w[:-1] if len(w) > 4 and w[-1] in "ey" else w


MARKS = re.compile("[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]+")  # accents and other marks that combine with a letter


GREEK = {ord(c): n for c, n in zip("αβγδεζηθικλμνξπρσςτφϕχψω", "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma sigma tau phi phi chi psi omega".split())}


def plain(text):
    """Without accents, so Gokcen finds Gökçen, and with β1 as beta1, the way people type it."""
    return text if text.isascii() else MARKS.sub("", unicodedata.normalize("NFKD", text)).translate(GREEK)


def words(text):
    text = plain(text).lower()
    whole = re.findall(r"[a-z0-9]+(?:_[a-z0-9]+)+", text)  # keep names like max_wait whole as well as in parts
    return [stem(w) for w in re.findall(r"[a-z0-9]+(?:[.\-][0-9]+[a-z]*)*", text) if w not in STOP] + whole


def role_words(role):
    if not role:
        return []
    out = words(role)
    for pat, extra in ROLES:
        if re.search(r"\b(?:" + pat + ")", role, re.I):
            out += words(extra)
    return out


OCCASION = re.compile(r"\b(?:launch|production|buying|purchase|adoption|readiness|vendor|evaluation|assessment|review|decision)\b ?", re.I)


def subject_of(query):
    """What a question is about, without the occasion for asking: "AWS Lambda launch review" is about AWS Lambda."""
    rest = OCCASION.sub("", query).strip()
    return rest if re.search(r"[A-Z]", rest) else query


def role_topic(role, part=0):
    """The few words to search for on behalf of a role, or None for a role we know nothing about."""
    return next((" ".join(extra.split()[3 * part:3 * part + 3]) for pat, extra in ROLES if role and re.search(r"\b(?:" + pat + ")", role, re.I)), None)


def role_view(query, role):
    """The question as a role means it, for choosing the part of a page to show."""
    extra = next((x for pat, x in ROLES if role and re.search(r"\b(?:" + pat + ")", role, re.I)), "")
    return f"{subject_of(query) if extra else query} {' '.join(extra.split()[:9])}".strip()


def for_role(query):
    """True for a question as role_view words it: it asks for whatever a role needs, not for one fact."""
    return any(query.endswith(" ".join(extra.split()[:9])) for _, extra in ROLES)


def role_kind(role):
    """The place in ROLES of the line of work a role belongs to, or None."""
    return next((n for n, (pat, _) in enumerate(ROLES) if role and re.search(r"\b(?:" + pat + ")", role, re.I)), None)


def broad_role(query):
    """The line of work whose needs a question worded by role_view asks for as a whole: "AWS Lambda", and not "AWS Lambda longest timeout of a function"."""
    n, extra = next(((n, x) for n, (_, extra) in enumerate(ROLES) if query.endswith(x := " ".join(extra.split()[:9]))), (None, ""))
    plain_words = [w for w in re.findall(r"\b[a-z][a-z\-]+\b", query[:len(query) - len(extra)]) if words(w) and w not in ("plan", "paid", "pro", "free", "service", "platform")]
    return n if len(plain_words) < 3 else None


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


ASKS_TABLE = re.compile(r"\b(?:tables?|rows?|columns?|standings|balance sheets?|statements? of|10-?[KQ]|medals?|census|line item)\b", re.I)


PERIOD = re.compile(r"(?:as of |at |year ended )?(?:january|february|march|april|may|june|july|august|september|october|november|december)(?: \d{1,2})?[,:]*|(?:form )?(?:10|20|8)-?[kqf]", re.I)  # a period or a form, not a line of the accounts


def asked_rows(s, query):
    """Rows whose own label stands in the question, such as "Total current assets": {row number: words in the label}"""
    if s.kind != "table":
        return {}
    cells = [c.strip() for u in units(s)[1][1:] for c in u.strip().strip("|").split("|")]
    if len(cells) > 60 and sum(not c for c in cells) > .55 * len(cells):
        return {}  # the drawing of a knock-out bracket, whose lines are not rows about anyone
    q, asked, at = words(query), set(name(query)), {}
    for i, w in enumerate(q):
        at.setdefault(w, []).append(i)
    spans = {}
    for n, u in enumerate(units(s)[1]):
        for c in u.strip("| ").split(" | ")[:3]:
            c = re.sub(r"\[\s*\w{1,3}\s*\]|\([A-Z]{1,3}\)|\*|(?<=\w) \([^()\s]{1,12}\)$", "", c)  # "Length of day (hrs)" is asked for in any unit
            ws = words(c)
            if ws and re.search(r"[^\W\d_]|^\s*\d+\.\d+\s*$", c) and not DATE.search(c) and not PERIOD.fullmatch(c.strip()) and ws[-1] not in ("sheet", "statement", "table", "million") and set(name(c)) <= asked:
                spans.setdefault(n, set()).update((i, i + len(ws)) for i in at.get(ws[0], []) if q[i:i + len(ws)] == ws)
    # A word many rows share, such as the status "end-of-life", does not pick out a row.
    count = {}
    for v in spans.values():
        for x in v:
            count[x] = count.get(x, 0) + 1
    spans = {n: {x for x in v if count[x] < 4} for n, v in spans.items()}
    # "Nova Max" in the question does not ask for the row called "Nova".
    every = {x for v in spans.values() for x in v}
    own = {n: [b - a for a, b in v if not any(c <= a and b <= d and (c, d) != (a, b) for c, d in every)] for n, v in spans.items()}
    return {n: max(v) for n, v in own.items() if v}


MINOR = {"Navigation", "Footer", "Sidebar"}
SOURCES = re.compile(r"\b(?:references|citations|notes|footnotes|bibliography|external links|see also|further reading)\b(?: \(|$)", re.I)
ASKS_NUMBER = re.compile(r"\b(?:how (?:many|much|long|far|old|big|fast|often)|when|date|limit|max\w*|min\w*|price|cost|fee|rate|number|size|population|default|percent\w*|score|length|height|width|depth|weight|mass|area|radius|diameter|distance|speed|duration|capacity)\b", re.I)


# Words that describe the question, not the subject.
ASKING = set(words("definition define meaning mean explain describe tell find list exact exactly sentence answer say state statement according please give show whether"))
NUM = re.compile(r"\d[\d,.]*")
COUNT = re.compile(r"\b(?:(?:only|just|exactly|at least|at most|up to) (?:one|a single)|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b", re.I)
PRONOUN = re.compile(r"(?:It|Its|They|Their|This|These)\b")


def subjects(s):
    """For each sentence of a section: the number of the sentence that names its subject."""
    out = []
    for line in s.content.split("\n"):
        start = len(out)
        for u in ([line] if line.startswith("|") else sentences(line)):
            out.append(out[-1] if len(out) > start and PRONOUN.match(u) else len(out))
    return out


def units(s):
    """The smallest pieces worth quoting: rows of a table, or sentences."""
    if s.kind == "table":
        lines = s.content.split("\n")
        cut = next((i for i, x in enumerate(lines) if re.fullmatch(r"\|(?: --- \|)+", x)), 0) + 1
        return lines[:cut], lines[cut:]
    if s.kind == "chart":
        return [], []
    return [], [t for line in s.content.split("\n") for t in ([line] if line.startswith("|") else sentences(line))]


# ---------- names: "Nova" is not "Nova Max", and one product's section does not answer for another ----------
NAME = re.compile(r"[^\W_]+(?:[.\-]\d[^\W_]*)*\+*")
CODE = re.compile(r"(?=.*[^\W\d_])(?=.*\d)")  # letters and digits together, like X-4o
SUFFIX = re.compile(r"\s*(?:\((?:table|chart|part \d+ of \d+)\)|\[\w{1,3}\])", re.I)


def name(text):
    """The words of a name, compared exactly apart from case and a plural s."""
    raw = NAME.findall(SUFFIX.sub("", plain(text)))
    # "Gasherbrum I" ends in a numeral, "how do I" does not
    ws = (w.lower() for n, w in enumerate(raw) if w.lower() not in STOP or w == "I" and n and raw[n - 1][0].isupper())
    return tuple(w[:-1] if len(w) > 3 and w[-1] == "s" and w[-2] != "s" else w for w in ws)


def row_label(u):
    """The cell that names a row, which may come after a rank such as "14."."""
    row = [x for x in re.split(r"(?<!\\)\|", u.strip().strip("|"))]
    return name(next((c for c in row[:3] if re.search(r"[^\W\d_]", c)), row[0]))


COMMON = r"(?:current|latest|new|annual|monthly|yearly|daily|total|average|compare|list|find|get|show|official|cheapest|best|top|recommended|supported|is|are|does)\b"
LINE_LABEL = re.compile(r"\s*(?:[-*+•]\s+)?\**([^:*|.]{2,40}?)\**\s*:\**\s")


def named(labels, asked):
    """Which of these sibling labels the question names. The longest name wins, so Nova Max is not also Nova."""
    seen, have = Counter(w for x in labels for w in set(x)), Counter(asked)
    hits = []
    for x in labels:
        own = [w for w in x if seen[w] <= len(labels) / 2] or x  # "plan" says nothing when every label has it
        if own and all(w in have for w in own):
            hits.append(x)
    return {x for x in hits if not any(set(x) < set(y) and all(have[w] < 2 for w in x) for y in hits)}


def is_proper(word, text, query):
    """Whether a word is used as a name: it holds a digit, or the page writes it with a capital in mid-sentence."""
    if CODE.match(word):
        return True
    uses = re.findall(r"(?<=[a-z,] )" + re.escape(word) + r"s?\b", text, re.I)
    if uses:
        return sum(u[0].isupper() for u in uses) >= .7 * len(uses)
    return bool(re.search(r"\S\s+" + re.escape(word[0].upper() + word[1:]), query))


class Names:
    """What the question names on this page, and which parts are about something else with a similar place or name."""

    def __init__(self, page, query):
        self.asked = name(query)
        text, query = plain("\n".join(s.content for s in page.slices)), plain(query)
        seen = {}

        def proper(w):
            if w not in seen:
                seen[w] = is_proper(w, text, query)
            return seen[w]
        self.proper = proper
        paths = {s.slice_id: [name(x) for x in s.title.split(" > ")] for s in page.slices}
        # Titles hold a heading and the one above it, so the tree is put back together from those pairs.
        groups, above = {}, {}
        # Without real headings, titles are only the lines above tables and say nothing about neighbours.
        for path in paths.values() if page.signals.get("headed", True) else ():
            if path[-1]:
                up = path[-2] if len(path) > 1 else None
                groups.setdefault(up, {})[path[-1]] = 1
                above.setdefault(path[-1], up)
        hits = {}
        for up, labels in groups.items():
            hit = named(list(labels), self.asked) if len(labels) > 1 else set()
            hit = {x for x in hit if any(self.proper(w) for w in x if w in self.asked)}
            if hit:
                hits[up] = hit

        def elsewhere(path):
            x, up = path[-1], path[-2] if len(path) > 1 else None
            for _ in range(6):
                if x and x not in hits.get(up, {x}):
                    return True
                if up is None or up not in above:
                    return False
                x, up = up, above[up]
        near = set(words(query))
        # A part whose whole title is in the question is what was asked for, wherever it stands.
        full = lambda s: len(t := set(words(SUFFIX.sub("", s.title.split(" > ")[-1])))) > 2 and len(t & near) >= .6 * len(t)
        own = {s.slice_id for s in page.slices if full(s)}
        self.away = {sid for sid, path in paths.items() if sid not in own and elsewhere(path)}
        self.rows, self.lead, self.starts = {}, {}, {}
        labels = {x for path in paths.values() for x in path if x}
        for s in page.slices:
            if s.kind == "table":
                mine = [row_label(u) for u in units(s)[1]]
                self.rows[s.slice_id] = (mine, named(list(dict.fromkeys(x for x in mine if x)), self.asked))
                labels |= set(mine)
        # Longer names on this page that hold a name from the question plus a word the question does not have.
        # Both must be used as labels here, or "Nova battery" would count as a longer Nova.
        known = [x for x in labels if x and set(x) <= set(self.asked)]
        self.longer = [(x, y) for x in known for y in labels if len(y) > len(x) and not set(y) <= set(self.asked)
                       and any(y[i:i + len(x)] == x for i in range(len(y)))]

    def lead_in(self, s):
        """Rows whose label starts with the name asked for and shares the most words with it, so I is not II."""
        if s.slice_id not in self.starts:
            mine, q = self.rows[s.slice_id][0], self.asked
            pairs = {p for x in mine for p in zip(x, x[1:])}
            ok = {w for n, w in enumerate(q) if self.proper(w) and not (n and (q[n - 1], w) in pairs)}
            run = [next((n for n, w in enumerate(x) if w not in q), len(x)) if x and x[0] in ok else 0 for x in mine]
            self.starts[s.slice_id] = [n and n == max(run) for n in run]
        return self.starts[s.slice_id]

    def about(self, s, i, unit):
        """1 when the unit can be about what was named, less when it belongs to something else."""
        k = .3 if s.slice_id in self.away else 1
        if s.kind == "table":
            mine, hit = self.rows[s.slice_id]
            if hit:
                k *= .4 if mine[i] and mine[i] not in hit else 1
            elif self.lead_in(s)[i]:  # "Titan Saturn VI" for Titan, but not "Blue Nile" for Nile
                k *= 2.5
            return k
        if s.slice_id not in self.lead:
            self.lead[s.slice_id] = subjects(s), units(s)[1]
        lead = self.lead[s.slice_id]
        ws = name(lead[1][lead[0][i]])  # "It has 8 GB" is about whatever the sentence before it names
        # 500+ is not 500, and X-4o is not X-4
        if any(w not in ws and any(v not in self.asked and re.fullmatch(re.escape(w) + r"(?:[a-z]{1,2}|\++)", v) for v in ws) for w in self.asked if re.search(r"\d", w)):
            return k * .4
        m = LINE_LABEL.match(unit)
        if m and (x := name(m[1])) and set(x) <= set(self.asked) and m[1][0].isupper():
            k *= 2.5  # "Free: 100 projects" reads like a row of a table
        if self.longer:
            count = lambda x: sum(ws[j:j + len(x)] == x for j in range(len(ws)))
            here = set(ws)
            for x, y in self.longer:
                if here.issuperset(y) and count(y) and count(x) <= count(y):
                    k *= .4
                    break
        return k


def missing_names(page, query):
    """Names in the question that the page never uses, so the closest line is about something else."""
    query = plain(query)
    text = plain("\n".join([page.title, page.url, page.text, page.raw, *(s.title + "\n" + s.content for s in page.slices)]))
    out = []
    toks = list(re.finditer(NAME, query))
    for n, m in enumerate(toks):
        w = m.group()
        if w.lower() in STOP or w.isdigit() or PERIOD.fullmatch(w) or re.fullmatch(r"(?:FY|CY|Q|H)\d{1,4}", w):  # a period, not a name
            continue
        after = toks[n + 1].group() if n + 1 < len(toks) and query[m.end():toks[n + 1].start()].isspace() else ""
        if CODE.match(w):
            parts = re.findall(r"[^\W\d_]+|\d+|\+", w)
            if not re.search(r"(?<![^\W_])" + r"[\s.\-]*".join(map(re.escape, parts)) + r"s?(?![^\W_]|\+)", text, re.I):
                out.append(w)
        elif w[0].isupper() and re.fullmatch(r"\d{1,4}(?:\.\d+)?", after) and not YEAR.match(after):
            # "Fone 17" on a page that only has a Fone 16
            has = {x.lower() for x in re.findall(r"\b" + re.escape(w) + r"[\s\-]+v?(\d+(?:\.\d+)?)", text, re.I)}
            if has and after not in has:
                out.append(f"{w} {after}")
        elif w[0].isupper() and not w.isupper() and (n and not re.search(r"[.?!:][\"”’')]*\s+$", query[:m.start()]) or after[:1].isupper() and not after.isupper() and not ASKS_NUMBER.match(w) and not re.match(COMMON, w, re.I)) and w.rstrip("s").lower() not in text.lower():
            out.append(w)
    return out


def weigh(s):
    return .1 if re.fullmatch(r"(?:.* > )?(?:table of )?contents", SUFFIX.sub("", s.title), re.I) and s.content.count("\n-") > 3 else .5 if re.search(r"\b(?:rejected|alternatives considered|open issues|change ?log)\b", s.title, re.I) else .15 if SUFFIX.sub("", s.title) in MINOR else .35 if SOURCES.search(s.title) else 1


EXHIBIT = re.compile(r"\b(?:incorporated (?:herein )?by reference|(?:plan|agreement|indenture|trust|by-?laws|certificate)\b.{0,200}\b(?:10|8)-[KQ]\b)|^\| \d{1,3}\.\d{1,3}\b.{0,8}\| [A-Z].{25,}", re.I)
# The main statements of a company's accounts often carry no title in the file, but each has lines no other table has together.
STATEMENTS = [
    (r"balance sheets?|financial position|financial condition", ("cash and", "receivable", "inventor", "total current assets", "total assets", "goodwill", "accounts payable", "total current liabilities", "total liabilities", "retained earnings", "equity")),
    (r"statements? of (?:consolidated )?(?:income|operations|earnings)|income statements?", ("sales", "revenue", "cost of", "selling, general", "operating income", "interest expense", "before income taxes", "provision for", "net income", "net earnings", "per share", "diluted")),
    (r"cash flows?", ("net income", "depreciation", "operating activities", "investing activities", "financing activities", "capital expenditures", "beginning of", "end of")),
]


def main_statements(page, query):
    """The ids of the tables that are the statement a question names."""
    out = set()
    for named, lines in STATEMENTS:
        if re.search(rf"\b(?:{named})\b", query, re.I):
            for s in page.slices:
                if s.kind == "table":
                    labels = "\n".join(u.strip("| ").split(" | ")[0].lower() for u in units(s)[1])
                    if sum(x in labels for x in lines) >= 5:
                        out.add(s.slice_id)
    return out


PRINTED = re.compile(r"([^\W\d_][^|]{3,80}?)((?: [†‡*]?[-+−]?\d[\d,.]*(?:%|[MBKG])?\*?){3,})$")  # a row of a printed table that was read as a line of text: "Model A, large 37.1 60.0 39.4"


def printed_row(u, asked):
    """How many words the name of such a row has, when the question holds them all and one is a name with a number in it."""
    m = PRINTED.fullmatch(u)
    label = name(m[1]) if m else ()
    return len(label) if len(label) > 1 and set(label) <= asked and any(CODE.match(w) for w in label) else 0


LATEST = re.compile(r"\b(?:latest|newest|most recent|current)\b", re.I)
SOME_YEAR = re.compile(r"(?<![\d,.\-–/])(?:19|20)\d\d(?![\d,.]\d|\d)")


def editions(page, query):
    """For the latest of something that comes out again and again: the newest year among a page's headings, when they name several. Otherwise None."""
    if not LATEST.search(query) or SOME_YEAR.search(query):
        return None
    years = {int(y) for s in page.slices for y in SOME_YEAR.findall(s.title.split(" > ")[-1])}
    return max(years) if len(years) > 2 else None


LONG = r"(?:mm|cm|km|m|metres?|meters?|in|inch(?:es)?|ft|feet|yards?|miles?)\b|[\"”″′]|\s?[x×]\s?\d"
WHILE = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)\b"
MEASURES = [(re.compile(said, re.I), re.compile(rf"(?:\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve))[\s\-]?(?:{unit})", re.I)) for said, unit in (
    (r"\b(?:dimensions?|height|width|depth|how (?:tall|wide|high|deep|far)|(?:bag|bags|luggage|baggage|photo|paper|screen|parcel|envelope|package|room|bed) size|size (?:in (?:inches|cm|mm|feet)|limits? for (?:bags?|luggage|parcels?)))\b", LONG),
    (r"\b(?:weight|how (?:heavy|much does \w+ weigh))\b", r"kg|kilos?|kilograms?|g\b|grams?|mg|lbs?|pounds?|oz|ounces?|tons?|tonnes?|t\b"),
    (r"\b(?:temperature|(?:boiling|freezing|melting) point|how (?:hot|cold))\b", r"°|º|degrees?|[CFK]\b"),
    (r"\b(?:duration|how (?:long|often)|how many (?:minutes|hours|days|weeks|months))\b", f"{WHILE}|{LONG}"))]


BESIDES = re.compile(r"(?:in addition to|apart from|aside from|besides|other than|as well as|unlike|instead of) ([^,;:]{4,90}),", re.I)


def score_units(page, query):
    """[(score, slice, unit number)] for every unit that shares a word with the query."""
    q = [w for w in words(query) if w not in ASKING] or words(query)
    qs, digits = set(q), bool(ASKS_NUMBER.search(query))
    measure = next((unit for said, unit in MEASURES if said.search(query)), None)
    pairs = set(zip(q, q[1:]))
    given = {x.strip(".,") for x in NUM.findall(query)}
    by_year = any(YEAR.match(x) for x in given)
    rows, docs = [], []
    for s in page.slices:
        head, body = units(s)
        title = words(s.title + " " + " ".join(head))
        lead = subjects(s) if s.kind != "table" else None
        for i, u in enumerate(body):
            if u.startswith("|") and s.kind != "table":
                continue  # the same row is offered from the table's own slice
            ws = words(u)
            if qs & set(ws):
                rows.append((s, i, u, ws, title)); docs.append([(ws, 1), (title if not lead or lead[i] == i else title + words(body[lead[i]]), .5)])
    out, about = [], Names(page, query)
    runs = set(zip(all_q := words(query), all_q[1:]))
    # Tables the question calls by name: "Final standings", "Consolidated balance sheets"
    own = set(words(re.split(r"\s+[-|–—]\s+", page.title)[0]))  # an info box carries the page's name, which is no table's name
    called = {s.slice_id for s in page.slices if s.kind == "table" and set(words(SUFFIX.sub("", s.title.split(" > ")[-1]))) != own and len(t := words(SUFFIX.sub("", s.title.split(" > ")[-1]))) > 1 and set(zip(t, t[1:])) <= runs}
    short = {w for w in re.findall(r"\b[A-Z]{2,4}\b", query)} - set(re.findall(r"\b[A-Z]{2,4}\b", page.title))
    short |= {k for k, said in COLUMNS.items() if re.search(said, query, re.I)}
    heads = {s.slice_id: bool(short & set(re.findall(r"\b[A-Z]{2,4}\b", " ".join(units(s)[0])))) for s in page.slices if s.kind == "table"} if short else {}
    accounts = bool(re.search(r"\b(?:10-?[KQ]|20-?F|annual report|fiscal|balance sheet)\b", query, re.I))
    held = bool(HOLDING.search(query))
    aside = set()  # what the judges who disagreed wrote
    if held:
        after, before = False, []
        for s in page.slices:
            for i, u in enumerate(units(s)[1]):
                if len(u) < 200 and (m := SEPARATE.search(u) or SPEAKS.fullmatch(u.strip())):
                    after = (m[1] or m[2]).lower() != "delivered"
                    if not after and before is not None:  # what came first was a summary, or counsel arguing the case
                        aside.update(before)
                        before = None
                if after:
                    aside.add((s.slice_id, i))
                elif before is not None:
                    before.append((s.slice_id, i))
    main = main_statements(page, query) if accounts else ()
    ours, version = {x for x in given if YEAR.match(x)}, bool(re.search(r"\bversions?\b", query, re.I))
    other = set()  # tables whose columns are all for other years than the ones asked about
    if ours:
        for s in page.slices:
            if s.kind == "table" and (years := set(re.findall(r"\b(?:19|20)\d\d\b", " ".join(units(s)[0] + units(s)[1][:2])))) and not years & ours:
                other.add(s.slice_id)
    newest = editions(page, query)
    asked_words, asked_name = set(words(query)), set(name(query))
    called_so, judged = set(words(page.title)), bool(re.search(r"\bv\. ", query))
    headings = {tuple(words(SUFFIX.sub("", s.title.split(" > ")[-1]))) for s in page.slices}
    # "status code 1009": the very thing asked about, unlike the number in a name ("Nova 500") or in the page's own title
    codes = {x for x in re.findall(r"\b[a-z]{3,} (\d{3,})\b", query) if not YEAR.match(x) and x not in page.title}
    column, priced = asks_column(query), for_role(query) and " pricing " in query
    whole = bool(re.search(r"\b(?:all rounds|full tournament|overall|final standings)\b", query, re.I)) or column and not re.search(r"\bgroup\b", query, re.I)
    tabular, asked = bool(ASKS_TABLE.search(query)), {s.slice_id: asked_rows(s, query) for s in page.slices if s.kind == "table"}
    found = column and any(heads.get(k) and rows_ for k, rows_ in asked.items())  # the team's own row is there, so the event's total is not what was meant
    for (s, i, u, ws, title), sc in zip(rows, bm25(q, docs)):
        cover = (len(qs & set(ws)) + .8 * len(qs & set(title) - set(ws))) / len(qs)
        sc *= (.3 + cover) * weigh(s)
        if pairs:
            sc *= 1 + .5 * len(pairs & set(zip(ws, ws[1:]))) / len(pairs)
        if digits:  # the answer is a number that the question did not already contain
            new = {x.strip(".,") for x in NUM.findall(re.sub(r"\[\d+\]", "", u))} - given
            sc *= 1.3 if any(not (by_year and YEAR.match(x)) for x in new) or COUNT.search(u) else .45
        if (m := BESIDES.match(u)) and len(qs & set(words(m[1]))) >= 2:
            sc *= .3  # "In addition to the main conference papers, ..." goes on about others
        if measure:
            sc *= 2.5 if measure.search(u) else .5  # "1 carry-on bag" has a number, but no size
        if u.startswith("[Image:") or CAPTION.match(u) and s.kind != "table":
            sc *= .5  # captions repeat the question's words without answering it
        k = about.about(s, i, u)
        sc *= k
        printed = s.kind != "table" and printed_row(u, asked_name)
        if printed:
            sc *= (2 + min(3, printed)) * 1.3
        if s.kind == "table" and k > .3:  # a row whose own label is in the question, like a country or a year
            if hit := asked[s.slice_id]:
                if i in hit:
                    sc *= (2 + min(3, hit[i])) * (1 + .3 * (min(4, len(hit)) - 1))
            else:
                labels = [set(words(c)) for c in u.strip("| ").split(" | ")[:3]]
                if any(c and c <= qs for c in labels):
                    sc *= 2
        if held:  # what the court decided, in the words courts decide with
            sc *= (1.7 if DECIDES.search(u) else 1) * (.3 if (s.slice_id, i) in aside else 1)
        if accounts and EXHIBIT.search(u):
            sc *= .1  # the list of attached papers shares many words with a question about the accounts
        if tabular:
            sc *= 1.5 if s.kind == "table" else .7
            if s.kind == "table" and s.slice_id in called:
                sc *= 2
            elif s.slice_id in main and i in asked[s.slice_id]:
                sc *= 6
            elif accounts and s.kind == "table" and i in asked[s.slice_id] and re.search(r"\b(?:balance sheets?|financial position|statements? of)\b", s.title + s.content[:250], re.I):
                sc *= 2  # a line item is asked for as the main statement shows it, not as a note breaks it down
        if any(heads.values()):  # "GF" names a column, so only a table with that column can answer
            sc *= (1.6 if not column or i not in asked[s.slice_id] else 5) if heads.get(s.slice_id) else 1.6 if printed else .06 if found else .3
        if s.slice_id in other:
            sc *= .4
        if newest and (years := SOME_YEAR.findall(s.title.split(" > ")[-1]) or SOME_YEAR.findall(u)):  # "2018 report" does not answer for the latest one
            sc *= min(1.5, max(.3, 1.5 - .3 * (newest - max(map(int, years)))))
        if judged and CITES.match(u):
            sc *= .4  # points to another decision
        if priced and MONEY.search(u):
            sc *= 3 if RATE.search(u) else 1.6  # "$0.20 per million requests" says more about a price than "generous free tier"
        if codes and codes & {x.strip(".,") for x in NUM.findall(u)}:
            sc *= 2.5
        if whole and s.kind == "table" and re.search(r"\bGroup (?:[A-Z]|\d|stage)\b", s.title):
            sc *= .4
        if s.kind != "table":
            if (label := re.match(r"([A-Z][\w -]{3,28}): \S", u)) and len(lw := set(words(label[1].replace("-", " ")))) > 1 and lw <= asked_words:
                sc *= 3  # "Python-Version: 3.9" when the question asks for the Python version
            if version:
                sc *= 2.2 if re.search(r"\b\d+\.\d+\b", u) else .7
            if ws and (len(ws) > 2 or re.search(r"\d", u)) and set(ws) <= called_so:
                sc *= .2  # the title again
            elif u.startswith("- ") and len(ws) < 9 and tuple(ws) in headings:
                sc *= .1  # an entry in the page's own table of contents
        if len(ws) < 3 and s.kind != "table" or u.startswith("- ↑"):
            sc *= .4
        if re.search(r"(?:\. ?){6,}", u):
            sc *= .1  # a line of a table of contents, with its row of dots
        out.append((sc, s, i))
    return sorted(out, key=lambda x: -x[0])


MONEY = re.compile(r"[$€£₹]\s?\d")
RATE = re.compile(r"[$€£₹]\s?\d[\d.,]*\s*(?:USD\s*)?(?:/|per\b|(?:a|an|each|every) (?:month|year|user|seat|hour)|for (?:each|every))", re.I)
COLUMNS = {"GF": r"\bgoals (?:for|scored)\b", "GA": r"\bgoals (?:against|conceded)\b", "GD": r"\bgoal difference\b", "ERA": r"\bearned run average\b"}  # what sports tables call their columns


def asks_column(query):
    """True when what is asked for is one number in a table of results, such as the goals a team scored."""
    return any(re.search(said, query, re.I) for said in COLUMNS.values())


HOLDING = re.compile(r"\b(?:holdings?|held|majority opinion|court.s opinion|opinion|ruling|ruled)\b|\bv\. ", re.I)
DECIDES = re.compile(r"\b(?:we (?:hold|conclude|therefore|think|find|reverse|affirm|cannot|reject|are (?:of (?:the )?opinion|persuaded|convinced))|is hereby|it is (?:emphatically|clear|settled)|can(?:not| hardly) be|must be|(?:the|our) constitution(?:al)? (?:requires?|forbids?|prohibits?|protects?|guarantees?)|amendment (?:requires?|forbids?|prohibits?|protects?|guarantees?))\b", re.I)
RULES = re.compile(r"\b(?:we (?:(?:now|therefore|thus|accordingly|also|further|again) ){0,2}(?:hold|conclude)\b|our holding|requires? us to (?:recognize|conclude|hold)|we are (?:of the opinion|convinced)|we think it (?:clear|plain))\b", re.I)
SPEAKS = re.compile(r"(delivered) the opinion of the court\.?|(?:, )?(concurring|dissenting)(?: in (?:part|(?:the )?(?:judgment|result)))?(?: and (?:concurring|dissenting) in part)?\.?", re.I)  # a line of its own, after the judge's name
SEPARATE = re.compile(r"\bjustice\b[^\n]{0,120}?\b(delivered|dissenting|concurring)\b|\b(separate|dissenting|concurring) opinion of (?:mr\. |the )?(?:chief )?justice\b", re.I)


def rank_all(page, query, dates=()):
    """Ranks whole slices and single units together, since each says something about the other. The last few answers are kept with the page."""
    kept, key = page.__dict__.setdefault("ranked", {}), (query, tuple(dates), len(page.slices))
    if key not in kept:
        if len(kept) > 3:
            kept.pop(next(iter(kept)), None)
        kept[key] = rank_page(page, query, dates)
    out, scored = kept[key]
    return list(out), list(scored)


def rank_page(page, query, dates):
    q = words(query)
    qs = set(q) or {""}
    body = [words(s.content) for s in page.slices]
    whole = bm25(q, [[(words(s.title), 5), (b, 1)] for s, b in zip(page.slices, body)])
    whole = [sc * (.5 + len(qs & set(b + words(s.title))) / len(qs)) * weigh(s) * (.15 if len(b) < 6 else 1)
             for s, b, sc in zip(page.slices, body, whole)]
    away = Names(page, query).away
    whole = [w * (.3 if s.slice_id in away else 1) for s, w in zip(page.slices, whole)]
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
    if lines := key_lines(page, query, dates):
        high = 1.2 * (scored[0][0] if scored else 1)
        scored = [(high, *n) for n in lines] + [x for x in scored if (x[1], x[2]) not in lines]
        out = [(x + 9 * any(s is n[0] for n in lines), s) for x, s in out]
    return sorted(out, key=lambda x: -x[0]), scored  # stable, so ties keep page order


def group_of(body, i):
    """The row above that names a group of rows: "Asia | Asia | Asia", or a label with nothing beside it."""
    def is_group(u):
        c = [x.strip() for x in re.split(r"(?<!\\)\|", u.strip().strip("|"))]
        return len(c) > 1 and c[0] and (len(set(c)) == 1 or not any(c[1:])) and not re.search(r"\d{3}", c[0])
    if is_group(body[i]):
        return None
    return next((n for n in range(i - 1, max(-1, i - 60), -1) if is_group(body[n])), None)


def cut(s, first, last=None, picks=None):
    """Part of a slice, word for word. Its id alone is enough to find it again."""
    head, body = units(s)
    if picks is not None:
        lead = {}
        for i in picks:
            if (g := group_of(body, i)) is not None and g not in picks:
                lead[i] = g
        rows, shown = [], None
        for i in picks:
            if i in lead and lead[i] != shown:
                rows.append(body[lead[i]]); shown = lead[i]
            rows.append(body[i])
        return Slice(f"{s.slice_id}~{'.'.join(map(str, picks))}", s.kind, s.title, "\n".join(head + rows))
    text, line_of = "", [n for n, line in enumerate(s.content.split("\n")) for _ in ([line] if line.startswith("|") else sentences(line))]
    for i in range(first, last + 1):
        text += ("" if not text else " " if line_of[i] == line_of[i - 1] else "\n") + body[i]
    return Slice(f"{s.slice_id}~{first}-{last}", s.kind, s.title, text)


def short_name(title, most=60):
    if len(title) <= most:
        return title
    last = title.rsplit(" > ", 1)[-1]
    return last if len(last) <= most else last[:most - 3].rsplit(" ", 1)[0] + "..."


SHORT = 250  # tokens: a stretch of prose this short is offered whole, since a quote from it would save little and could miss the point


STRETCH, EXCERPT, MOST = 170, 330, 750  # tokens: one stretch of prose, and all stretches offered together


def room_for(page):
    """A short page is cheap to read anyway, so what is quoted from it must be shorter still. From a very long one a little more is worth it."""
    size = sum(s.tokens for s in page.slices)
    return max(260, min(EXCERPT, size // 20), min(MOST, size // 30))


CITES = re.compile(r"(?:see|cf\.|accord|but see|e\. ?g\.|ibid|id\.)\b|.{0,80}\b\d+ (?:U\. ?S\.|F\. ?(?:2d|3d)|S\. ?Ct\.) \d+[^a-z]*$", re.I)


def stretches(scored, query):
    """The runs of neighbouring sentences that say most about the question: [(value, slice, first, last)], best first"""
    value, out = {}, []

    def worth(of):  # each further sentence adds less, so a long run of faint matches does not beat one that answers
        return sum(v * .4 ** n for n, v in enumerate(sorted(of, reverse=True)[:5]))
    for sc, s, i in scored:
        if s.kind == "section" and SUFFIX.sub("", s.title) not in MINOR and s.tokens >= 8:  # a site's name or footer says nothing
            value.setdefault(s.slice_id, (s, {}))[1][i] = sc
    for s, of in value.values():
        size = [tokens(u) + 1 for u in units(s)[1]]
        lines = units(s)[1]
        if s.tokens > 150 and sum(len(u) < 60 and not re.search(r"[.!?|]$", u) for u in lines) >= .7 * len(lines):
            best = max(of, key=of.get)  # a list of short lines, such as the header of a document: only the line itself says something
            out.append((of[best], s, max(0, best - 1), min(len(lines) - 1, best + 1)))
            continue
        if s.tokens <= SHORT:
            out.append((worth(of.values()), s, 0, len(size) - 1))
            continue
        runs, a, room = [], 0, 0
        for b, n in enumerate(size):
            room += n
            while a < b and (room > STRETCH or a not in of):
                room, a = room - size[a], a + 1
            if b in of:
                runs.append((worth(of[i] for i in range(a, b + 1) if i in of), a, b))
        lead = subjects(s)
        taken, had = set(), len(out)
        for total, a, b in sorted(runs, key=lambda x: -x[0])[:60]:  # a long section has a run for every line, and the best few are enough
            if len(out) - had == 12:
                break
            if taken & set(range(a, b + 1)):  # what an earlier stretch left over, when it says something itself
                free = [n for n in range(a, b + 1) if n not in taken]
                best = max((n for n in free if n in of), key=of.get, default=None)
                if best is None:
                    continue
                a, b = best, best
                while a - 1 in free:
                    a -= 1
                while b + 1 in free:
                    b += 1
                total = worth(of[i] for i in range(a, b + 1) if i in of)
            if a == b or sum(size[a:b + 1]) < STRETCH / 2:  # room for what surrounds a lone sentence
                a, b = a - (a > 0 and a - 1 not in taken), b + (b + 1 < len(size) and b + 1 not in taken)
            while a > 0 and a - 1 not in taken and (CITES.match(lines[a]) or CITES.match(lines[a - 1])):
                a -= 1  # a reference to other cases stands behind the sentence it supports
            first = lead[a] if 0 < a - lead[a] < 4 and not taken & set(range(lead[a], a)) else a
            out.append((total, s, first, b))
            taken |= set(range(first, b + 1))
    return sorted(out, key=lambda x: -x[0])[:60]


def said(stretch):
    _, s, a, b = stretch
    return set(words(SUFFIX.sub("", s.title.split(" > ")[-1]) + " " + " ".join(units(s)[1][a:b + 1])))


ASKS_VERSION = re.compile(r"\bversions?\b", re.I)
IN_VERSION = re.compile(r"\b(?:starting (?:with|in|from)|beginning (?:with|in)|since|requires?|(?:introduced|added|changed|removed|deprecated|available) (?:in|since)) (?:[\w.]+ ){0,3}?v?\d+(?:\.\d+)+", re.I)


def version_lines(scored, query, picked, room=90, most=2):
    """The sentences that say from which version something holds and that no picked stretch has: each may tell of another version."""
    if not ASKS_VERSION.search(query):
        return []
    asked, had, out = set(words(query)), {(s.slice_id, n) for _, s, a, b in picked for n in range(a, b + 1)}, []
    for sc, s, i in scored:
        u = units(s)[1][i]
        if s.kind != "section" or (s.slice_id, i) in had or weigh(s) < 1 or not IN_VERSION.search(u) or len(asked & set(words(u))) < 3:
            continue
        if (n := tokens(u)) <= room:
            out.append((sc, s, i, i))
            room -= n
        if len(out) == most:
            break
    return out


VERSUS = re.compile(r"(.+?)\s+(?:versus|vs\.?|v/s|compared (?:to|with)|as opposed to|rather than)\s+(.+)", re.I)
BETWEEN = re.compile(r"\b(?:differences?|distinction|compar(?:e|ing|ison)|differs?)\b.*?\b(?:between|of)\s+(.+?)\s+(?:and|or|from|to)\s+(.+)", re.I)
CHANGED = re.compile(r"\b(?:before|old|older|previous(?:ly)?|earlier|prior|formerly)\b.*\b(?:versus|vs|and|after|new|newer|now)\b", re.I)
THEN = r"\b(?:previously|formerly|prior to|used to|no longer|in (?:earlier|older|previous) (?:versions|releases)|until|before)\b"
NOW = r"\b(?:now|as of|since|starting (?:with|in|from)|beginning with|from (?:version )?[\d.]+ on\w*|instead|new)\b"


def sides(query):
    """The two things a question compares, as patterns to find each in a sentence, or None."""
    if not (m := VERSUS.search(query) or BETWEEN.search(query)):
        return None
    a, b = ([w for w in re.findall(r"[^\W_]+(?:[.\-_/]+[^\W_]+)*", x.lower())] for x in m.groups())
    if not a or not b:
        return None
    both = set(a) & set(b) - {"in", "of", "the", "a"}
    spans = []
    for side, near in ((a, -1), (b, 0)):
        at = [i for i, w in enumerate(side) if w in both]
        spans.append(side[at[0]:at[-1] + 1] if len(at) > 1 else side[near:][:1])  # "timestamp with time zone", or the word next to "versus"
    if spans[0] == spans[1]:  # one thing at two times
        return (re.compile(THEN, re.I), re.compile(NOW, re.I)) if CHANGED.search(query) else None
    return tuple(re.compile(r"(?<![^\W_])" + r"[\W_]+".join(map(re.escape, x)) + r"(?![^\W_])", re.I) for x in spans)


def other_side(scored, ranked, query, first):
    """For a question about a difference: the stretch with the best sentence about each side, when the first stretch does not hold it."""
    out, asked = [], set(words(query))
    for this, that in (pair, pair[::-1]) if (pair := sides(query)) else ():
        for only in (True, False):  # a sentence about this side alone says more about it than one that names both
            line = next(((s, i) for sc, s, i in scored if s.kind == "section" and this.search(u := units(s)[1][i]) and not (only and that.search(u)) and len(set(words(u)) - asked) > 3 and sc >= .12 * scored[0][0]), None)
            if line and (best := next((x for x in ranked if x[1] is line[0] and x[2] <= line[1] <= x[3]), None)):
                if best is not first and best not in out:
                    out.append(best)
                break
    return out


def excerpt(scored, query, room=EXCERPT, known=(), many=0):
    """The best stretches of a page as one part, so that a reader who opens a single part still gets every fact."""
    ranked = stretches(scored, query)
    if not ranked:
        return None
    many_asked = many
    picked, many = [], many or 3 + (room > 450) + (room > 600)
    _, s0, i0 = next(x for x in scored if x[1].kind == "section")
    first = next((x for x in ranked if x[1] is s0 and x[2] <= i0 <= x[3]), ranked[0])  # the best single sentence is always in it
    rest = [x for x in ranked if x is not first]
    top = rest[0][0] if rest and cut(*first[1:]).tokens < 40 else ranked[0][0]  # one short line is seldom the whole answer
    order = [first, *(x for x in rest if x[0] >= .3 * top)]
    if HOLDING.search(query) and (ruling := max(ranked, key=lambda x: x[0] * max(3 if RULES.search(u) else 1 if DECIDES.search(u) else 0 for u in units(x[1])[1][x[2]:x[3] + 1]))):
        room += 90
        order, sure = [order[0], ruling, *order[1:]], (first, ruling)  # what the court decided belongs in it, whatever words it uses
    elif more := other_side(scored, ranked, query, first):
        room += 90
        order, sure = [first, *more, *(x for x in order[1:] if x not in more)], (first, *more)
    else:
        sure = (first,)
    asked, told, quoted = set(words(query)) - set(known), set(), set()
    while order:
        # After the first, a stretch counts for the words of the question that nothing picked so far has mentioned.
        x = order.pop(0) if not picked or HOLDING.search(query) or order[0] in sure else order.pop(max(range(len(order)), key=lambda n: order[n][0] * (.25 + len(asked & said(order[n]) - told) / max(1, len(asked - told)))))
        told |= asked & said(x)
        _, s, a, b = x
        if len(picked) == many or any(y[1] is s and a <= y[3] and b >= y[2] for y in picked):
            continue
        lines = {u for u in units(s)[1][a:b + 1] if len(u) > 40}
        if lines and len(lines & quoted) > .5 * len(lines) and not any(x is y for y in sure):
            continue  # the same words again, from another example on the page
        p = cut(s, a, b)
        if p.tokens <= room or any(x is y for y in sure):
            quoted |= lines
            picked.append(x)
            room -= p.tokens
    if picked and not many_asked:
        picked += version_lines(scored, query, picked)
    return join([cut(s, a, b) for _, s, a, b in closed(picked)])


GAP = 130  # tokens


def closed(picked, gap=GAP):
    """Two stretches of one section with little between them become one: the exception often stands in the sentences left out."""
    out = []
    for x in picked:
        v, s, a, b = x
        size = [len(u) / 4 for u in units(s)[1]]
        near = next((n for n, y in enumerate(out) if y[1] is s and s.kind == "section" and sum(size[min(b, y[3]) + 1:max(a, y[2])]) <= gap), None)
        if near is None:
            out.append(x)
        else:
            y = out[near]
            out[near] = (y[0], s, min(a, y[2]), max(b, y[3]))
    return out


def join(parts):
    """Several stretches as one slice, each word for word, under an id that says where they stand."""
    text, last = "", None
    for p in parts:
        name = SUFFIX.sub("", p.title.split(" > ")[-1])
        text += ("\n[...]\n" if text else "") + (f"[{name}]\n" if last not in (None, name) else "") + p.content
        last = name
    return Slice("+".join(p.slice_id for p in parts), parts[0].kind, parts[0].title, text)


def tables(page, scored, room=700):
    """The page's tables of limits or prices as one part. Nobody can say beforehand which of their rows a role needs, so as many as fit."""
    parts, seen = [], set()
    for sc, s, _ in scored:
        if s.kind != "table" or s.slice_id in seen or sc < .15 * scored[0][0] or len(parts) == 4:
            continue
        seen.add(s.slice_id)
        if s.tokens <= room:
            p = s
        else:
            rows = []
            for n in dict.fromkeys(n for _, t, n in scored if t is s):
                if cut(s, 0, picks=sorted([*rows, n])).tokens <= .6 * room:  # leaves some for the next table
                    rows.append(n)
                if len(rows) == 12:
                    break
            if not rows:
                continue
            p = cut(s, 0, picks=sorted(rows))
        parts.append(p)
        room -= p.tokens
    if parts and room >= 120 and any(s.kind == "section" for _, s, _ in scored) and (said := excerpt(scored, "", room)) and said.tokens <= room + 40:
        parts += [get_slice(page, x) for x in said.slice_id.split("+")[:6 - len(parts)]]  # "these prices end in March" stands beside the table
    return join(parts) if len(parts) > 1 else parts[0] if parts else scored[0][1]


def survey(page, query, scored, room=600, most=12):
    """One line from each of a page's many short sections, for a page that gives every limit or price a heading of its own."""
    if not re.search(r"\b(?:limits|pricing)\b", query):
        return None
    lines = {}
    for sc, s, i in scored:
        if s.kind == "section" and s.slice_id not in lines and s.tokens <= 400 and SUFFIX.sub("", s.title) not in MINOR and re.search(r"\d", units(s)[1][i]):
            lines[s.slice_id] = cut(s, i, i)
    if len(lines) < 9:
        return None
    picked = []
    for p in lines.values():
        if p.tokens <= 90 and p.tokens <= room and len(picked) < most:
            picked.append(p)
            room -= p.tokens + 8
    order = {s.slice_id: n for n, s in enumerate(page.slices)}
    return join(sorted(picked, key=lambda p: order[p.slice_id.partition("~")[0]])) if len(picked) >= 6 else None


HONOURS = r"\b(?:award|winner|recipient|laureate|nominee|finalist|inductee|honou?ree)s?\b"


def roster(page, query, scored, most=11):
    """Who or what is on a page that gives each winner a heading of its own: the opening words, then each heading with its first line."""
    if not re.search(HONOURS, query, re.I) or not re.search(HONOURS, page.title, re.I):
        return None
    last = lambda s: SUFFIX.sub("", s.title.split(" > ")[-1])
    seen = Counter(last(s) for s in page.slices if s.kind == "section" and s.tokens >= 20)
    each = [s for s in page.slices if s.kind == "section" and s.tokens >= 20 and seen[last(s)] == 1 and len(last(s).split()) > 2 and last(s) not in page.title and weigh(s) == 1]
    if len(each) < 4:
        return None
    start = next((s for _, s, _ in scored if s.kind == "section" and s not in each and s.tokens <= 200 and s.title.split(" > ")[-1] not in MINOR and page.slices.index(s) < page.slices.index(each[0])), None)
    first = [next((n for n, u in enumerate(units(s)[1][:4]) if len(u.split()) > 2), None) for s in each]  # not the lone word "Abstract"
    parts = [cut(s, n, n) for s, n in zip(each, first) if n is not None]
    parts = ([start] if start else []) + [p for p in parts if p.tokens <= 90]
    return join(parts[:most]) if len(parts) > 4 else None


def introduced(page, query, s, row, p):
    """A row of facts with the page's own first words: "Born: 12 June 1806" does not say who was."""
    lead = asked_kinds(query) and opening(page)
    if not lead:
        return p
    of, n = lead
    body, told = units(of)[1], set(words(p.content))
    adds = n + 1 < len(body) and set(words(query)) & set(words(body[n + 1])) - set(words(body[n])) - told  # the next sentence, when it says more of what was asked: "He designed Orr Bridge"
    more = cut(of, n, n + 1) if adds else cut(of, n, n)
    out, name = join([p, more if more.tokens <= 130 else cut(of, n, n)]), squash(row.strip("| ").replace(" | ", ", "))
    out.title = f"Exact match: {name if len(name) <= 110 else name[:107] + '...'} [{short_name(s.title, 40)}]"
    return out


def passages(page, query, scored, direct=False, most=2):
    wide = for_role(query)
    if wide and any(s.kind == "table" for sc, s, _ in scored if sc >= .6 * scored[0][0]):
        return [tables(page, scored)]
    if wide and (all_of_them := survey(page, query, scored)):
        return [all_of_them]
    if scored and not direct and (everyone := roster(page, query, scored)):
        return [everyone]
    if scored and scored[0][1].kind == "section" and not direct:
        best = excerpt(scored, query, room_for(page) + 250 * wide, words(page.title), 6 * wide)
        whole = best and "+" not in best.slice_id and next((s for s in page.slices if s.slice_id == best.slice_id.partition("~")[0] and best.tokens >= (.55 if s.tokens <= 350 else .8) * s.tokens), None)
        if whole:
            return [whole]
        if best:
            _, s, i = scored[0]
            body, lead = units(s)[1], subjects(s)[i]
            line = squash(body[i] if lead == i else body[lead][:80] + (" " if len(body[lead]) <= 80 else "... ") + body[i])
            best.title = f"Exact match: {line if len(line) <= 110 else line[:107] + '...'} [{short_name(best.title, 40)}]"
            return [best]
    out, used, rows = [], set(), Names(page, query).rows
    top = scored[0][0] if scored else 0
    for sc, s, i in scored:
        if len(out) == most or sc < .45 * top:
            break
        if (s.slice_id, i) in used:
            continue
        if s.tokens < (60 if s.kind == "table" else SHORT):
            out.append(introduced(page, query, s, units(s)[1][i], s) if direct and not out and s.kind == "table" else s)
            used |= {(s.slice_id, n) for n in range(len(units(s)[1]))}
            continue
        head, body = units(s)
        if s.kind == "table" and i == 0 and head and body[0].split("|")[1:2] == next((h for h in head if h.startswith("|")), "").split("|")[1:2]:
            continue  # a second line of headings is not an answer
        if s.kind == "table":
            named = asked_rows(s, query)
            picks = sorted([n for x, t, n in scored if t is s and (n in named and i in named or x >= .6 * sc or n != i and rows[s.slice_id][0][n] in rows[s.slice_id][1])][:5])
            p = cut(s, 0, picks=picks)
            if s.tokens <= 1000 and not direct and not any(re.search(r"\d", c) or c.strip() and c.strip() != body[n].strip("| ").split(" | ")[0].strip() for n in picks for c in body[n].strip("| ").split(" | ")[1:]) and any(re.search(r"\d", x) for x in body[i + 1:]):
                p = s  # only a heading, such as "Assets" above a list whose total has no name: the figures are in the rows below
            name = squash(body[i].strip("| ").replace(" | ", ", "))
            used |= {(s.slice_id, n) for n in range(len(body))}  # one entry per table
        else:
            lead = subjects(s)[i]
            a, b = lead if 0 < i - lead < 4 else max(0, i - 1), min(len(body) - 1, i + 1)
            if direct and not out and len(body[i]) > 40:  # the line that states the fact, and the one before it when only that one says of whom
                about = set(words(subject(page)))
                tells = lambda n: len(about & set(words(body[n]))) >= .5 * len(about)
                a, b = i if tells(i) or i == a or not tells(a) else a, i
            p, name = cut(s, a, b), body[i] if lead == i else body[lead][:80] + (" " if len(body[lead]) <= 80 else "... ") + body[i]
            used |= {(s.slice_id, n) for n in range(a, b + 1)}
        if s.kind == "table" and not out and not direct and not ASKS_TABLE.search(query) and not asks_column(query) and p.tokens < STRETCH:
            # Not a question about a table, so what the text says about it belongs beside the row.
            said = max((x for x, t, _ in scored if t.kind == "section"), default=0)
            if said >= .3 * sc and (more := excerpt(scored, query, room_for(page) - p.tokens // 2)) and "~" in more.slice_id:
                parts = more.slice_id.split("+")[:2]
                p = join([p, *(get_slice(page, x) for x in parts)])
                out.append(p)
                p.title = f"Exact match: {name if len(name) <= 110 else name[:107] + '...'} [{short_name(s.title, 40)}]"
                return out
        if direct and not out and s.kind == "table" and p is not s and (told := introduced(page, query, s, body[i], p)) is not p:
            out.append(told)
        elif p is s:
            out.append(s)
        elif p.tokens < .8 * s.tokens:
            name = name if len(name) <= 110 else name[:107] + "..."
            p.title = f"Exact match: {name} [{short_name(s.title, 40)}]"
            out.append(p)
    return out


def winner(page, query):
    """The row that holds the most, least, second highest and so on, when the question asks for one."""
    from .answer import Question
    from .extreme import explain, extreme
    e = None if missing_names(page, query) else extreme(page, query, Question(query).like)
    if e:
        p = cut(e["slice"], 0, picks=[e["at"]])
        p.title = f"{e['name'][:80]}. {explain(e)[:120]} [{short_name(e['slice'].title)}]"
        return p


WHOLE_SET = re.compile(r"\b(reviews|comments|replies|answers|ingredients|steps|instructions|requirements)\b", re.I)


def beside(page, part, other, code, room=1300):
    """A part made of the facts a role needs, with what the words of the question lead to put after it, as far as that adds something and fits."""
    def clash(x, y):
        (a, _, m), (b, _, n) = x.partition("~"), y.partition("~")
        if a != b:
            return False
        if not m or not n or "-" not in m or "-" not in n:
            return True
        (p, q), (r, t) = map(int, m.split("-")), map(int, n.split("-"))
        return p <= t and r <= q
    have = part.slice_id.split("+")
    more = [get_slice(page, x) for x in (other.slice_id.split("+") if other else ()) if not any(clash(x, y) for y in have)]
    out, left = [part], room - part.tokens
    for p in more[:12 - len(have)]:
        if p and p.tokens <= left and sum(bool(code.search(u)) for u in p.content.split("\n")) < .3 * (p.content.count("\n") + 1):  # commands say how to set a limit, not what it is
            out.append(p)
            left -= p.tokens
    return join(out) if len(out) > 1 else part


def outline(page, query, most, dates=()):
    ranked, scored = rank_all(page, query, dates)
    order = [s for _, s in ranked]
    if (kind := broad_role(query)) is not None:
        from .needs import CODE as CODE_LINE, KINDS, digest
        met, part = digest(page, KINDS[kind]) if kind < len(KINDS) else ((), None)
        if len(met) > 1:
            part = beside(page, part, next(iter(passages(page, query, scored)), None), CODE_LINE)
            rest = [s for s in order if s is not part and (s.kind != "section" or s.tokens >= 5 and SUFFIX.sub("", s.title) not in MINOR)][:most - 1]
            return [{"slice_id": s.slice_id, "kind": s.kind, "title": short_name(s.title, 70 if "~" not in s.slice_id else 150), "tokens": s.tokens} for s in [part, *rest]]
    for n, p in enumerate([] if missing_names(page, query) else passages(page, query, scored, bool(key_lines(page, query, dates)))):
        order = [s for s in order if s is not p]
        order.insert(2 * n, p)  # quote, best section, second quote, next section
    if best := winner(page, query):
        order.insert(0, best)
    # "Customer reviews of X" asks for all of them, not for the few lines that repeat the question's words.
    if (m := WHOLE_SET.search(query)) and (s := next((s for s in page.slices if s.kind == "section" and s.tokens <= 1500 and m[1].lower().rstrip("s") in SUFFIX.sub("", s.title.split(" > ")[-1]).lower()), None)):
        order = [s] + [x for x in order if x is not s]
    # Several rows of a short table are given with the rest of it, and with the notes of a short page: what is left out may be the exception or the suspension.
    if order and (m := re.match(r"([^~+]+)~\d+(?:\.\d+)+(?:\+|$)", order[0].slice_id)) and (t := next((s for s in page.slices if s.slice_id == m[1]), None)) and t.kind == "table" and t.tokens <= 250 and sum(s.tokens for s in page.slices if SUFFIX.sub("", s.title) not in MINOR) <= 600:
        notes = [s for s in page.slices if s.kind == "section" and SUFFIX.sub("", s.title) not in MINOR and s.tokens >= 8]
        name = order[0].title
        order = [join([t, *notes[:3]]) if notes and sum(s.tokens for s in notes) <= 250 else t] + [s for s in order[1:] if s is not t]
        if order[0] is not t:
            order[0].title = name
    # A laureate's page is short, and which of several winners did what is only in its part "Work".
    if order and re.search(r"nobelprize\.org/prizes/[^?#]+/facts/?$", page.url) and order[0].kind == "section" and (did := next((s for s in page.slices if re.fullmatch(r"(?:.* > )?Work", SUFFIX.sub("", s.title))), None)):
        first = order[0]
        if did.slice_id not in re.split(r"[~+]", first.slice_id) and did.tokens <= 400:
            order[0] = join([first, did])
            order[0].title = first.title
    # Menus, footers and lone headings only cost the reader; they are listed when there is nothing else.
    real = [s for s in order if s.kind != "section" or s.tokens >= 5 and SUFFIX.sub("", s.title) not in MINOR]
    return [{"slice_id": s.slice_id, "kind": s.kind, "title": short_name(s.title, 70 if "~" not in s.slice_id else 150), "tokens": s.tokens}
            for s in (real or order)[:most]]


def get_slice(page, slice_id):
    if "+" in slice_id:
        ids = slice_id.split("+")
        parts = [get_slice(page, x) for x in ids] if len(ids) <= 12 else [None]
        return join(parts) if all(parts) else None
    base, mark, part = slice_id.partition("~")
    s = next((s for s in page.slices if s.slice_id == base), None) or next((s for s in page.slices if s.slice_id.startswith(base + "-")), None)
    if not s or not mark:
        return s
    n = len(units(s)[1])
    if s.kind == "table" and re.fullmatch(r"\d{1,6}(?:\.\d{1,6}){0,11}", part):
        picks = [int(x) for x in part.split(".")]
        return cut(s, 0, picks=picks) if max(picks) < n else None
    if s.kind == "section" and re.fullmatch(r"\d{1,6}-\d{1,6}", part):
        a, b = map(int, part.split("-"))
        return cut(s, a, b) if a <= b < n else None
    return None


def best_sentence(page, query, dates=()):
    """The line shown as the reason for a search result."""
    for _, s, i in rank_all(page, query, dates)[1][:20]:
        u = units(s)[1][i]
        if s.kind != "table" and 20 <= len(u) <= 400:
            return u
    return ""


def best_line(page, query, s):
    """The row or sentence of this slice that fits the question best."""
    base, body = s.slice_id.partition("~")[0], set(units(s)[1])
    return next((u for _, t, i in rank_all(page, query)[1] if t.slice_id == base and (u := units(t)[1][i]) in body), "")


def long_lines(page):
    if "long_lines" not in page.__dict__:
        page.__dict__["long_lines"] = {u for s in page.slices if s.kind == "section" for u in s.content.split("\n") if len(u) > 60}
    return page.__dict__["long_lines"]


def repeats(page, other):
    """True for a page that says what the other says, word for word: a mirror, or the same manual for another version."""
    a, b = long_lines(page), long_lines(other)
    return len(a) > 5 and len(a & b) >= .6 * len(a)


RANKED_LIST = re.compile(r"\b(?:top|best) \d+\b|\b\d+ (?:best|top)\b|\bcompared by experts\b", re.I)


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
    t += min(.16, .1 * s.get("tested", 0))
    if not s.get("tested") and RANKED_LIST.search(page.title):
        t -= .12  # a ranked list that shows no measurement of its own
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
