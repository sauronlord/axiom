"""Answers a question with no link: finds sources, reads the best few together and picks the line they support."""
import asyncio
import datetime as dt
import difflib
import json
import math
import re
from collections import Counter
from urllib.parse import urlsplit

from .extreme import SUPER, asked, explain, extreme
from .page import YEAR, tokens
from .rank import ASKING, ASKS_NUMBER, NUM, PRONOUN, STOP, cut, get_slice, missing_names, outline, score_units, units, words
from .search import find

SOURCES = 6        # opened and compared for one question
FIND_SECONDS = 5   # a person is waiting, so slow sites are left out sooner than for an agent
ENOUGH = .5        # below this much of the question covered, saying "not found" is the honest answer
HERE = words("location")[0]  # what "where" stands for
VAGUE = set(words("many much per make made get have has use used uses can need take current currently now today without mean means work works his her he she him they their name tell me please find"))
# Sentences that announce an answer instead of giving it
TEASER = re.compile(r"\b(?:we(?:'ll| will)? (?:cover|explain|show|explore|discuss|look at)|learn (?:what|how|about|more)|read (?:more|on|also)|also read|keep reading|here's how|if you want to|let['’]?s (?:go|look|see)|our (?:\w+ )?(?:calculator|guide|tool|article)|in this (?:article|guide|post|lesson|section)|this (?:article|guide|post|page) (?:is|covers|explains)|after (?:studying|reading) this|find out)\b|\b(?:top \d+|list of)\b", re.I)
SOURCE_LIST = re.compile(r"\b(?:References|Citations|Bibliography|Further reading|External links|See also|Footnotes)\b")
EXAMPLE = re.compile(r"\b(?:in (?:the following|this|our) example|for example|e\.g\.|suppose|let's say|consider the following)", re.I)
COMMAND = re.compile(r"`[^`]+`|\b[a-z]+ (?:[a-z]+ )?--?[a-z][\w-]*|\bHEAD\b")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
# What people ask against what pages write
SAME = {"tall": "height high elevation metres", "tallest": "highest", "highest": "tallest", "high": "height elevation", "old": "age born", "cost": "price fee", "price": "cost", "fee": "cost price", "deep": "depth", "long": "length duration",
        "far": "distance", "big": "size area", "biggest": "largest", "largest": "biggest", "heavy": "weight mass", "wrote": "author written writer", "invented": "inventor", "phone": "telephone contact",
        "die": "death died", "born": "birth", "won": "winner win titles champions wins", "win": "won winner titles champions", "max": "maximum", "min": "minimum", "salary": "pay", "founded": "founder founders established", "founder": "founded founders",
        "wife": "spouse married", "husband": "spouse married", "married": "spouse wife husband", "built": "commissioned constructed construction builder", "build": "built constructed", "started": "began founded", "made": "created manufactured",
        "population": "populous people inhabitants residents populated", "people": "population populous", "live": "population inhabitants residents", "populous": "population", "populated": "population populous", "independence": "independent", "language": "languages spoken", "cup": "titles",
        "money": "currency", "where": "location located situated", "job": "occupation", "kids": "children", "area": "size km", "speed": "fast km/h", "fastest": "speed", "use": "used", "climbed": "ascent summited summit", "created": "designed creator developed invented", "painted": "painter painting", "discovered": "discovery discoverer", "ceo": "chief executive"}


PERSON = r"(?:ceo|wife|husband|spouse|author|founder|president|prime minister|chief minister|captain|king|queen|owner|inventor|director)"
COUNTS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"hundred": 100}
# The unit an answer needs before it can answer: "how tall" is not answered by a number of climbers
NEEDS = [(r"\b(?:phone|telephone|contact|helpline|mobile) (?:number|no)\b", r"\+?\d[\d ()\-]{6,}\d"),
         (r"\b(?:price|cost|costs|fee|fees|salary|ticket)\b|^how much (?:is|are)\b", r"[$€£₹¥]|\b(?:rs|inr|usd|eur|gbp|rupees?|dollars?|euros?|pounds?|cents?|lakh|crore|free)\b"),
         (r"\bhow (?:tall|high|deep|far|wide)\b|\b(?:height|depth|distance|elevation|width)\b", r"\d\s*(?:m|km|ft|mi|cm|mm|nmi)\b|met(?:re|er)|mile|feet|foot|inch|light.year"),
         (r"\bhow long\b|\b(?:length|duration)\b", r"\d\s*(?:m|km|ft|mi|cm|h|s|min|hrs?)\b|met(?:re|er)|mile|feet|inch|year|month|week|day|hour|minute|second"),
         (r"\bpopulation\b|\bhow many people (?:live|are)\b", r"\d,\d{3}|\d{5}|\b(?:million|billion|lakh|crore)\b"),
         (r"\bhow heavy\b|\bweighs?\b|\b(?:weight|mass)\b", r"\d\s*(?:kg|g|lb|lbs|t)\b|kilogram|gram|pound|ton"),
         (r"\b(?:temperature|boiling|melting|freezing)\b", r"°|degree|celsius|fahrenheit|kelvin|\d\s*[CFK]\b"),
         (r"\bhow old\b|\bage\b", r"\byears?\b|\bage[ds]?\b|\bborn\b|\bold\b"),
         (r"\bhow fast\b|\bspeed\b", r"/ ?s\b|/ ?h\b|\bper\b|mph|kph|km")]


def expects(query):
    """The kind of thing an answer must hold: date, person, place, name, number, meaning, way, reason or None."""
    q = re.sub(r"[?.!]+$", "", query.lower().strip())
    if re.match(r"when\b", q) or re.search(r"\b(?:what|which) (?:year|date|day|month)\b", q):
        return "date"
    if re.match(r"why\b", q):
        return "reason"
    if re.search(r"\bhow (?:many|much|tall|deep|heavy|wide|high|old|far|fast|long|big|often|hot)\b", q):
        return "number"
    if asked(q) and not re.search(r"\b(?:value|price|height|size|length|limit|rate) of\b", q):
        return "name"
    if re.match(r"how (?:do|to|can|should) (?:i |you |we )?", q):
        return "way"
    if re.match(r"who(?:se|m)?\b", q) or re.search(rf"^(?:what is |what's |name )?(?:the )?{PERSON} of\b|\b{PERSON}(?:'s)? name\b|\b{PERSON}$", q):
        return "person"
    if re.match(r"where\b", q) or re.search(r"\b(?:capital|headquarters)\b(?! (?:gains?|letters?|expenditure|punishment))", q):
        return "place"
    if re.match(r"(?:which|what)\b.*\bfirst\b", q) and not ASKS_NUMBER.search(q):
        return "name"
    if re.match(r"(?:how|is|are|does|do|can|should)\b", q):
        return None
    if ASKS_NUMBER.search(q) or any(re.search(n, q) for n, _ in NEEDS) or re.search(r"\bpoint of\b|\bport\b|\bcode\b|\bprice\b", q):
        return "number"
    if re.match(r"(?:what (?:is|are)|what's|define|meaning of|what does)\b", q) and len([w for w in words(q) if w not in ASKING and w not in VAGUE]) <= 3 and not re.search(r"\b(?:of|in|for)\b", q.replace("meaning of", "")):
        return "meaning"
    return None


def private(query):
    """True for "what is my wifi password": no page can know."""
    return bool(re.match(r"\W*(?:what|where|when|who)(?:'s| is| are| was)\b.*\bmy\b(?! ip\b)", query, re.I))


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


FILLER = set("the this that these those with from for and its his her january february march april may june july august september october november december source image table list top also read more note here what which when according".split())


def plain_number(x):
    try:
        return float(x.replace(",", "").rstrip("."))
    except ValueError:
        return None


def facts(kind, line, query):
    """What this line says that the question did not: numbers, a date, or names. `query` may include the page title."""
    line = re.sub(r"\[ ?\w{1,4} ?\]", "", line)
    given = {plain_number(x) for x in NUM.findall(query)}
    if kind in ("number", "date"):
        nums = {n for x in NUM.findall(line) if (n := plain_number(x)) is not None} | {float(COUNTS[w]) for w in re.findall(r"[a-z]+", line.lower()) if w in COUNTS and w != "one"}
        nums -= given
        if kind == "date":
            return {n for n in nums if YEAR.match(str(int(n)))} | set(re.findall(rf"\b(?:\d{{1,2}} {MONTH}|{MONTH} \d{{1,2}})\b", line.lower()))
        return {n for n in nums if not YEAR.match(str(int(n)))} or nums  # a year beside the figure is not the figure
    known = set(words(query))
    if kind in ("person", "name") and not line.startswith("|") and len(line.split()) > 6:
        line = re.sub(r"^\W*[A-Z]\w* (?=[a-z])", "", line)  # a capital that only starts the sentence
    if kind == "way":
        return {x.strip("`") for x in COMMAND.findall(line)}
    if kind in ("person", "place", "name"):
        # In "India passed China" the answer is not China
        line = re.sub(r"\b(?:surpass\w*|overt\w+|followed by|followed closely by|ahead of|than|compared|passed|behind)\b[^.;|]*", "", line)
        return {w.lower() for w in re.findall(r"\b[^\W\d_a-z][^\W\d_]{2,}", line) if not set(words(w)) <= known and not (kind == "person" and w.isupper()) and w.lower() not in STOP and w.lower() not in FILLER}
    return {w for w in words(line) if w not in known and len(w) > 2}


def shared(a, b):
    """Facts two lines have in common. 8,849 and 8,848.86 are the same height."""
    return {x for x in a for y in b if x == y or isinstance(x, float) and isinstance(y, float) and min(x, y) > 100 and not YEAR.match(str(int(x))) and abs(x - y) <= .001 * max(x, y)}


class Question:
    def __init__(self, query):
        self.text, self.kind = query, expects(query)
        m = re.search(r"\bhow many (?:\w+ )??(\w+)\b(?= (?:are|is|in|does|do|did|can|has|have|should|on|were|was|to|of|players?)\b|$)", query.lower().rstrip("?. "))
        self.counted = {w for x in (m[1], m[1].rstrip("s")) for w in words(x)} if m else set()
        self.words = [w for w in dict.fromkeys(words(query)) if w in self.counted or w not in ASKING and w not in VAGUE] or words(query)
        if re.match(r"where\b", query, re.I):
            self.words.append(HERE)
        self.like = {w: {w} | {s for k, v in SAME.items() if w in words(k) or k == "where" and w == HERE for s in words(v)} for w in self.words}
        for x in re.findall(r"\b(?:without|not) (?:an? |any )?(\w{4,})", query.lower()):  # "without authentication" is written "unauthenticated"
            for w in words(x):
                self.like.get(w, set()).update({"un" + w, "non" + w})
        self.need = next((n for q, n in NEEDS if self.kind == "number" and re.search(q, query.lower())), None)
        self.topic = re.sub(r"^.*?\b(?:what is|what are|what's|define|meaning of|what does)\s+(?:an? |the )?|\s+(?:mean|means)?\W*$", "", query.lower()).strip(" ?") if self.kind == "meaning" else ""

    def spell(self, vocabulary):
        """Lets a mistyped word match the word on the page that it resembles."""
        for w in self.words:
            if len(w) > 4 and not self.like[w] & vocabulary:
                self.like[w].update(x for x in difflib.get_close_matches(w, [v for v in vocabulary if v[0] == w[0] and abs(len(v) - len(w)) < 3], 1, .8))

    def suits(self, line, near):
        """How well the form of a line suits the question: above 1 for a direct answer, 0 when it cannot be one."""
        low = line.lower()
        if self.need and not re.search(self.need, low + " " + near.lower(), re.I):
            return 0
        k = 1
        # "What is the population of Mumbai" is not answered by "the largest population of Parsis"
        m = re.search(r"\b(\w+) of (?:the )?([\w ]+?)\W*$", self.text.lower())
        if m and any(set(words(x[1])) and not set(words(x[1])) & {v for w in words(m[2]) for v in self.like.get(w, {w})} for x in re.finditer(rf"\b{re.escape(m[1])} of (?:the |an? |about |around |almost |approximately |nearly |over )*([^\W\d]+)", low)):
            k *= .5
        if self.kind == "number" and any(re.search(rf"\b{re.escape(w)}\w*(?: of (?:the )?\w+)? (?:of|is|was|stands at|:)? ?(?:about |around |over |almost |approximately |nearly |roughly )?[$€£₹]?\d", low) for w in re.findall(r"[a-z]{4,}", self.text.lower()) if set(words(w)) & set(self.words)):
            k *= 1.3  # "a population of 12 million"
        if self.kind == "number" and re.search(r"\d[^.;]{0,24}?\b(?:long|tall|high|deep|wide|old|away|apart)\b", low) and re.search(r"\bhow (?:long|tall|high|deep|wide|old|far)\b", self.text.lower()):
            k *= 1.25  # "330 metres (1,083 ft) tall"
        if self.kind == "number" and "%" not in self.text and "percent" not in self.text.lower() and re.search(r"(?:%|percent)[^.;]{0,30}\b(?:" + "|".join(re.escape(w) for w in re.findall(r"[a-z]{4,}", self.text.lower())) + r")\b", low):
            k *= .5  # a share of it, not the thing itself
        if self.kind == "date" and not line.startswith("|"):
            did = [x.start() for x in re.finditer(r"[a-z]+", low) if set(words(x.group())) & {v for w in self.words for v in self.like[w]}]
            when = [x.start() for x in re.finditer(r"\b(?:1\d|20)\d\d\b|\b(?:" + MONTH + r")\w* \d|\d(?:st|nd|rd|th)? (?:of )?(?:" + MONTH + r")", low)] if did else []
            k *= 1.25 if any(abs(a - b) < 32 for a in did for b in when) else .9
        if re.search(r"\b(?:without|excluding|except|apart from|not counting)\b", low) and not re.search(r"\b(?:without|excluding|except|not|no)\b", self.text.lower()):
            k *= .7
        # "The heart of an elephant weighs" is about the heart
        if any(set(words(x[2])) & set(self.words) and not set(words(x[1])) & {v for l in self.like.values() for v in l} for x in re.finditer(r"^\W*(?:the |an? )?(?:\w+ ){0,2}?(\w+) of (?:the |an? )?((?:\w+ ?){1,3})", low)) and self.kind in ("number", "person", "place"):
            k *= .5
        if self.counted:
            count = r"(?:\d[\d,.]*|" + "|".join(w for w in COUNTS if w != "one") + r")"
            ok = any(set(words(m[1])) & self.counted for m in re.finditer(count + r"((?: [\w\-]+){1,4})", low)) or line.startswith("|") and self.counted & set(words(low + " " + near)) or re.search(r"\b(?:number of|total)\b", low)
            # "How many international centuries" wants that word beside the count too
            m = re.search(r"\bhow many (\w+) (\w+)", self.text.lower())
            exact = not m or not set(words(m[2])) & self.counted or re.search(rf"\b{re.escape(m[1])} {re.escape(m[2])}", low)
            k *= (1.4 if exact else 1) if ok else .4
        if self.kind == "meaning":
            t = re.escape(self.topic)
            k *= 1.8 if re.match(rf"\W*(?:an? |the )?{t}s?\b(?:,[^,]{{3,60}},| ?\([^)]*\)|[ ]?[\w ]{{0,12}})? ?(?:\b(?:is|are|refers to|means)\b|:|–|—)\s*(?:an? |the |any |when |how |one |\w+)", low) else .5
        if self.kind == "way":
            k *= 1.3 if COMMAND.search(line) or re.match(r"\W*(?:\d+[.)] )?(?:to \w+|step \d|press|click|open|go to|select|run|use|divide|multiply|type|hold|take)\b", low) or re.search(r" [=÷×] |\bdivide|\bmultipl|\bpress\b", low) else .7
        if self.counted and re.search(r"\b(?:(?:fewer|less|more) than|at least|minimum)\b", low):
            k *= .7
        if self.kind == "reason":
            if re.search(r"(?:n['’]t|\bnot|\bno) (?:\w+ ){0,3}(?:reason|cause|because|due)", low):
                k *= .4
            k *= 1.3 if re.search(r"\b(?:because|due to|as a result|in memory|to house|in order to|caused by|reason|so that|commissioned)\b", low) else .8
        m = None
        if self.kind == "person" and (m := re.match(r"who (\w+)", self.text.lower())) and re.search(rf"\b{re.escape(m[1])} for\b", low):
            k *= .4  # built for someone is not built by them
        if self.kind == "person" and m and (v := [w for w in words(m[1]) if w in self.like]) and any(set(words(" ".join(low[:x.start()].split()[-7:]))) & self.like[v[0]] for x in re.finditer(r"\bby\b", low)):
            k *= 1.6
        if self.kind in ("name", "person") and re.search(r"\b(?:it|he|she|they|this) (?:is|was|are|were|has|had)\b", low):
            k *= .75  # says it of somebody named elsewhere
        if self.kind == "person" and not line.startswith("|") and not re.search(r"\b[A-Z][\w.'-]+ [A-Z][\w'-]+", re.sub(r"\b(?:" + "|".join(re.escape(w) for w in self.text.split() if w.isalpha()) + r")\b", "", line, flags=re.I)):
            k *= .5  # no full name in it
        if self.kind == "person" and not line.startswith("|") and re.search(rf"\b{PERSON}\b", self.text.lower()):
            # The line has to tie a full name to the post: "Ada Lovelace is the ...", "the president is Ada Lovelace"
            name = r"(?!The |An? |Prime |Chief )[A-Z][\w.'’-]+(?: [A-Z][\w.'’-]*){1,3}"
            tied = re.search(rf"{name},?(?: \([^)]*\))?,? (?:is|has been|serves|became|was (?:appointed|elected|sworn))\b|\b(?:is|by|named|wife|husband|spouse|ceo|president|minister|founder|captain|actress|actor)[:,]? {name}", line)
            k *= 1.25 if tied else .6
        if self.kind == "person" and re.match(r"who(?: is|'s)\b", self.text.lower()) and not re.search(r"\b(?:first|former|previous|last)\b", self.text.lower()):  # asks who it is now
            k *= .5 if re.search(r"\b(?:first|former|early|previous|then|longest-serving|deputy|ex)\b|\bwas\b(?! (?:appointed|elected|sworn))", low) else 1.3 if re.search(r"\b(?:current|incumbent|currently)\b", low) else 1
        if self.kind == "person" and m and not line.startswith("|") and (v := [w for w in words(m[1]) if w in self.like]):  # "who invented": a full name has to do the inventing
            name = r"\b[A-Z][\w.'’-]+ (?:[a-z]{1,3} )?[A-Z][\w'’-]+"
            did = [x.start() for x in re.finditer(r"\w+", line) if set(words(x.group())) & self.like[v[0]]]
            tied = any(0 <= at - x.end() < 70 for x in re.finditer(name, line) for at in did) or re.search(rf"\bby (?:[a-z.]+ ){{0,4}}{name}", line)
            k *= 1.2 if tied else .6
        if self.kind == "person" and re.search(rf"\b(?:the|an?) {PERSON}\b[^.]{{0,40}}? (?:is|are|was) (?:appointed|elected|chosen|responsible|the (?:head|leader|highest))", low):
            k *= .5  # describes the job, not who has it
        if re.search(r"\w/\w+/|[»›]|\bhome ?[/>]", low) and not line.startswith("|") and "http" not in low:
            k *= .3  # a breadcrumb
        years = [int(y) for y in re.findall(r"\b(?:1[5-9]|20)\d\d\b", low)]
        if years and max(years) < dt.date.today().year - 8 and re.search(r"^(?:what is|what's|how many|which|who is)\b", self.text.lower()) and self.kind in ("number", "person"):
            k *= next(k for age, k in ((20, .8), (60, .6), (9999, .35)) if max(years) > dt.date.today().year - age)  # an old figure for a question about today
        if re.search(r"\b(?:myth|claim(?:s|ed|ing)?|petition|alleged(?:ly)?|hoax|rumou?rs?|conspiracy|supposedly)\b", low):
            k *= .5
        letters = [c for c in line if c.isalpha()]
        if letters and self.text.isascii() and sum(c.isascii() for c in letters) < .5 * len(letters):
            k *= .4
        caps = [w for w in re.findall(r"[^\W\d_]{2,}", line) if len(w) > 3]
        if not line.startswith("|") and (len(caps) > 3 and sum(w[0].isupper() for w in caps) > .8 * len(caps) and not re.search(r"\b(?:is|are|was|were)\b", low) or re.search(r":\W*$", line)):
            k *= .4  # a heading or a label, not a statement
        return k


def candidates(page, q, most=6):
    """The lines of one page that fit the question best, with the line that answers a question written on the page."""
    out, seen = [], set()
    vocabulary = set(words(page.text))
    q.spell(vocabulary)
    wider = " ".join([q.text, *(v for k, v in SAME.items() if set(words(k)) & set(q.words) or k == "where" and "where" in q.text.lower().split()), *(x for w in q.words for x in q.like[w] if x != w and x in vocabulary)])
    if win := extreme(page, q.text, q.like):
        out.append({"slice": win["slice"], "at": win["at"], "line": units(win["slice"])[1][win["at"]], "local": None, "near": win["slice"].title, "page": page.title, "win": win})
        seen.add((win["slice"].slice_id, win["at"]))
    if q.counted or q.kind == "meaning":  # the form of the answer is known, so every line can be tried
        fit = [(s, i) for s in page.slices if s.kind != "table" for i, u in enumerate(units(s)[1]) if s.title != "Navigation" and 3 < len(u.split()) < 90 and re.search(r"[a-z]{2} (?:is|are|was|were|has|have|had|comprising|consists?|includes?|with|of|the)\b|: ", u) and not u.startswith(("|", "[")) and q.suits(u, "") > 1.2 and any(q.like[w] & set(words(u)) for w in q.words)]
        for s, i in fit[:4]:
            seen.add((s.slice_id, i))
            out.append({"slice": s, "at": i, "line": units(s)[1][i], "local": None, "near": s.title, "page": page.title, "win": None})
    for s in page.slices:  # "Population" is often a heading inside a fact box, with "• 2026 estimate" below it
        if s.kind == "table":
            group, taken = "", 0
            for i, u in enumerate(units(s)[1]):
                cells = [c.strip() for c in u.strip("| ").split(" | ")]
                if not cells[0].startswith("•"):
                    group, taken = cells[0], 0
                elif group and taken < 2 and any(q.like[w] & set(words(group)) for w in q.words) and len(words(group)) < 6:
                    taken += 1
                    seen.add((s.slice_id, i))
                    out.append({"slice": s, "at": i, "line": u, "local": None, "near": f"{group} {s.title}", "page": page.title, "win": None, "group": group})
    direct = [(sc, s, i) for sc, s, i in score_units(page, q.text)[:most * 3]]
    top = direct[0][0] if direct else 1
    more = score_units(page, wider)[:most * 3] if wider != q.text else []
    scale = top / more[0][0] if more else 1
    for sc, s, i in sorted(direct + [(sc * scale, s, i) for sc, s, i in more], key=lambda x: -x[0]):
        body = units(s)[1]
        asks = body[i] if re.search(r"\?\W*$", body[i]) else ""
        if asks and i + 1 < len(body):
            i += 1
        elif asks:
            continue
        if (s.slice_id, i) in seen or s.title == "Navigation" or re.match(r"\[(?:Table|Image)", body[i]) or re.search(r"\?\W*$", body[i]):
            continue
        seen.add((s.slice_id, i))
        out.append({"slice": s, "at": i, "line": body[i], "local": sc, "near": f"{asks} {s.title} {' '.join(x for x in units(s)[0] if '---' not in x) if s.kind == 'table' else ''}", "page": page.title, "win": None})
        if len(out) >= most * 2:
            break
    top = max((c["local"] for c in out if c["local"]), default=0) or 1
    for c in out:
        c["local"] = 1 if c["win"] else .9 if c["local"] is None else c["local"] / top
    return out


def stale(q, date):
    """Less for an old page when the answer changes over the years."""
    old = date and (dt.date.today() - dt.date.fromisoformat(date)).days / 365
    return .75 if old and old > 3 and q.kind in ("number", "name", "person") else 1


def weigh_up(q, sources, alone=False):
    """Scores every candidate line on every source together, best first."""
    pool = [c for s in sources for c in s["lines"]]
    df = Counter(w for c in pool for w in {w for w in q.words if q.like[w] & set(words(c["line"] + " " + c["near"] + " " + c["page"]))})
    value = {w: min(2.5, math.log(1 + (len(pool) + 1) / (df[w] + .5)) + .5) for w in q.words}  # a word nobody uses must not decide alone
    total = sum(value.values()) or 1
    for s in sources:
        for c in s["lines"]:
            own, near, title = set(words(c["line"])), set(words(c["near"])), set(words(c["page"]))
            around = set(words(" ".join(units(c["slice"])[1][max(0, c["at"] - 3):c["at"] + 4]))) if alone and c["slice"].kind != "table" else set()
            at_place = q.kind == "place" and re.search(r"\bin [A-Z]|, ?[A-Z]|\w , [A-Z]", c["line"])
            hit = lambda w: 1 if w in own else .93 if q.like[w] & own else .9 if w in around and w in title else .65 if q.like[w] & near else (.85 if alone else .5) if q.like[w] & title else .8 if at_place and w == HERE else 0
            c["cover"] = sum(value[w] * hit(w) for w in q.words) / total
            new = [w for w in q.words if not q.like[w] & title]  # on one page, its subject goes without saying
            c["backed"] = 0
            c["own"] = sum(value[w] * hit(w) for w in new) / sum(value[w] for w in new) if alone and new else 1
            c["facts"] = {x.lower() for x in re.findall(r"\w{2,}", c["win"]["name"])} if c["win"] else facts(q.kind, c["line"], q.text + (" " + c["page"] if alone else ""))
            c["form"] = 1 if c["win"] else q.suits(c["line"], c["near"]) * (.5 if SOURCE_LIST.search(c["near"]) or re.match(r"\W*↑|- (?:\d+ )+", c["line"]) else 1)
            c["fits"] = bool(c["win"]) or bool(c["form"]) and (q.kind in (None, "way", "meaning", "reason") or bool(c["facts"]))
            if c["win"]:
                c["cover"] = max(c["cover"], .95)
    for s in sources:
        s["lines"].sort(key=lambda c: -c["cover"] * (.5 + .5 * c["local"]) * c["form"] * (1 if c["fits"] else .3))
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
            if alone and q.kind in ("person", "place", "name"):  # the page naming the same one again and again
                c["backed"] = min(1, max((sum(f in d["facts"] for d in s["lines"][:8] if d is not c) for f in c["facts"]), default=0) / 3)
            c["backed"] = c["backed"] if alone and c["backed"] else max((sum(got.values()) / len(hosts) for got in votes.values()), default=0) if hosts else 0
            length = len(c["line"].split())
            c["score"] = ((3 if alone else 1.8) if c["win"] else c["form"] * own_label("| " + c["group"] if c.get("group") else c["line"], q, c["near"])) * c["cover"] ** 1.5 * (.5 + .5 * c["local"]) * (1 if c["fits"] else .3) * (.6 + .4 * s["trust"]) * (1 + .6 * c["backed"]) \
                * (1 - .04 * s["rank"]) * stale(q, s.get("date")) * (1.12 if c.get("first") else 1) \
                * (.35 if length > 120 else .7 if length > 60 or length < 3 and c["slice"].kind != "table" else 1) \
                * (.45 if TEASER.search(c["line"]) else 1) * (.4 if second_best(c["line"], q.text) else 1) * (.6 if q.kind == "number" and rival(c["line"], q.text) else 1) * (.6 if q.kind and EXAMPLE.search(c["line"]) else 1) * (.85 if PRONOUN.match(c["line"]) else 1) * (1.2 if q.kind == "way" and c["facts"] else 1)
        s["lines"].sort(key=lambda c: -c["score"])
    return sorted((s for s in sources if s["lines"]), key=lambda s: -s["lines"][0]["score"])


def own_label(line, q, near):
    """More for a row whose label is what the question asks about: "Spouse" for a wife, or "Kerala" in a table with capitals."""
    if not line.startswith("|"):
        return 1
    label = set(words(re.sub(r"\[[^\]]*\]", "", re.split(r"(?<!\\)\|", line.strip("| "))[0])))
    if not label or not all(any(x in q.like[w] for w in q.words) for x in label):
        return 1
    others = [w for w in q.words if not q.like[w] & label]
    return 2 if others and all(q.like[w] & set(words(near)) for w in others) else 1.4


def sure(q, c, alone=False):
    """Whether the best line is good enough to be shown as the answer."""
    if not c["fits"] or c["cover"] < ENOUGH or not_yet(q.text) or private(q.text) or q.kind == "meaning" and c["form"] < 1:
        return False
    if c["win"] or not alone or len(q.words) > 2 or q.kind not in ("number", "date", "person") or not re.match(r"\W*(?:who|when|how)\b", q.text, re.I) or c["line"].startswith("|"):
        return c["win"] is not None or c["form"] > .55 and (not alone or c["own"] >= .6)
    return c["form"] > 1 and c["own"] >= .6  # "who built it" matches a lot, so a sentence must say it outright


def read_page(page, query):
    """The best line of one page for a question: {slice, line, sure, note, name}, or None when nothing is close."""
    q = Question(query)
    lines = candidates(page, q)
    if not lines:
        return None
    top = outline(page, query, 1)  # the section that fits best as a whole breaks ties between single lines
    for c in lines:
        c["first"] = bool(top) and top[0]["slice_id"].split("~")[0] == c["slice"].slice_id.split("~")[0]
    ranked = weigh_up(q, [{"rank": 0, "host": "", "trust": .5, "lines": lines}], alone=True)
    lines = ranked[0]["lines"]
    c = next((c for c in lines if c["score"] >= .6 * lines[0]["score"] and sure(q, c, True)), lines[0])
    gone = lost(q, set(words(page.text + " " + page.title)))
    return {"slice": piece(c), "line": c["line"], "sure": sure(q, c, True) and not (gone and c["cover"] < .8), "note": explain(c["win"]) if c["win"] else None, "name": c["win"]["name"] if c["win"] else None, "all": ranked[0]["lines"]}


def lost(q, seen):
    """Words of the question, like the name of a cafe, that these pages never use in any form."""
    return [w for w in q.words if len(w) > 3 and not q.like[w] & seen and w != HERE and not SUPER.search(w)]


def piece(c):
    """The part an agent would open for this line: the row, or the sentence with its neighbours."""
    s, i = c["slice"], c["at"]
    if s.kind == "table":
        return cut(s, 0, picks=[i])
    return s if s.tokens < 60 else cut(s, max(0, i - 1), min(len(units(s)[1]) - 1, i + 1))


def unknown(page, query):
    """Names the page never uses, allowing for a slip in spelling."""
    seen = None
    for w in missing_names(page, query):
        seen = seen or {x for x in re.findall(r"[^\W\d_]{4,}", page.text.lower())}
        if not w.isalpha() or not difflib.get_close_matches(w.lower(), [x for x in seen if x[0] == w[0].lower()], 1, .8):
            return True
    return False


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
        lines = [] if unknown(page, query) else await asyncio.to_thread(candidates, page, q)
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
    if best:  # the best line that can stand as an answer, if one comes close to the top
        top = best["lines"][0]["score"]
        good = [(c["score"], n, s, c) for n, s in enumerate(ranked) for c in s["lines"] if c["score"] >= .6 * top and sure(q, c) and (c["cover"] >= .8 or not lost(q, set(words(s["page"].text + " " + s["page"].title))))]
        best = None
        if good:
            _, _, best, c = max(good, key=lambda x: (x[0], -x[1]))
            best["lines"].remove(c)
            best["lines"].insert(0, c)
    if best and lost(q, set().union(*(words(s["page"].text + " " + s["page"].title) for s in picked))):
        best = None  # part of the question is on none of the pages
    said = best["lines"][0]["facts"] if best else set()
    typed = q.kind in ("number", "date", "person", "place", "name")  # only facts of a kind can be compared
    opened = 0
    for s in ranked:
        # A source agrees when any of its strong lines gives the same fact, and that is then the line to show.
        same = next((c for c in s["lines"][:4] if typed and c["cover"] >= ENOUGH and shared(said, c["facts"])), None) if s is not best else None
        c = same or s["lines"][0]
        s["open"] = piece(c)
        s["line"], s["cover"], s["note"], s["name"] = c["line"], c["cover"], explain(c["win"]) if c["win"] else None, c["win"]["name"] if c["win"] else None
        opened += s["open"].tokens
        s["verdict"] = "answer" if s is best else "agrees" if same else "other" if best and typed and c["fits"] and c["cover"] >= .75 else "related"
    rest = [s for s in picked if not s["lines"]]
    for s in rest:
        s["line"], s["verdict"], s["open"], s["note"], s["name"] = "", "silent", None, None, None
    read = tokens(json.dumps(results)) + sum(s["outline_tokens"] for s in picked) + opened
    return best, ranked + rest, {"full": sum(tokens(s["page"].raw) for s in picked), "read": read, "kind": q.kind if q.kind in ("number", "date", "person", "place", "name") else None}
