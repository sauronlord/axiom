"""Finds the one line of a page that holds the kind of fact a question asks for: a release date, an opening year, a birth, a designer."""
import re

from .library import BUILT, NEWEST, THINGS, as_of, phrases, wanted, written
from .page import DATE, parse_date

YEAR = re.compile(r"(?<![\d,.])(?:1[0-9]|20)\d\d(?![\d,]\d|\d)")

RELEASED = re.compile(r"\brelease date\b|\bfinal\b|\bannounc|\breleased?\b|\bstable\b|\bpublished\b", re.I)
ASKS_RELEASE = re.compile(r"\b(?:when|dates?|releases?d?|came out|come out|ship\w*)\b", re.I)
UNFINISHED = re.compile(r"\b(?:rc|alpha|beta|candidate|superseded|end[- ]of[- ]life)\b|\d(?:rc|a|b)\d", re.I)
VERSION = re.compile(r"(?<![\w.\-/])v?(\d{1,3}(?:\.\d{1,3}){1,2})(?![\w\-/]|\.\d)")
WHOLE = re.compile(r"(?:[A-Za-z.]+ )?v?\s?(\d{1,3})(?: \(?LTS\)?)?")  # "v 22", "Node.js 22", as a row's own name

# What a question calls a fact: (words in the question, the label of an info box row, words in a sentence)
KINDS = [
    ("birth", r"\bbirth|\bborn\b", r"born|bapti[sz]ed|date of birth|birth date", r"\bborn\b|\bbapti[sz]ed\b|(?<!Associates )(?<!Partners )(?<!Company )\((?:[^()]{0,60}\b)?1\d{3}\b[^()]{0,30}[-–][^()]{0,30}\b[12]\d{3}\)"),
    ("name", r"\bnamesake|\bnamed (?:for|after)|\bname(?:d)? (?:to|origin)|origin of (?:the |its )?name|\bgave (?:his|her|its|their) name", r"named (?:after|for)|namesake|etymology", r"\b(?:re)?named (?:\w+ )?(?:after|for|in hono)|\bnamesake|\btakes its name|\bgave .{0,30}\bname\b|\bin hono[u]?r of\b"),
    ("design", r"\barchitect|\bdesign(?:er|ed|s)?\b", r"architects?|designers?|(?:engineering )?design(?:ed)? by|architect\(s\)|architect or builder|engineers?", r"\bdesign(?:ed)? (?:\w+ ){0,3}by\b|\barchitects?\b|\bdesigner\b"),
    ("dedicate", r"\bdedicat", r"dedicated|dedication", r"\bdedicated (?:on|in|by)\b|\bdedication\b"),
    ("launch", r"\blaunch", r"launch(?:ed)?(?: date)?", r"\blaunch(?:ed)?\b"),
    ("open", r"\bopen(?:ed|ing|s)?\b|\binaugurat", r"open(?:ed|ing)?(?: date)?|inaugurat\w*|date opened", r"\bopened\b|\binaugurated\b|\bopening\b|\b(?:was|were) (?:\w+ )?open\b"),
    ("found", r"\bfound(?:ed|ing|ation)\b|\bestablished\b", r"established|founded|formation|foundation|founding date", r"\b(?:was |were )?(?:founded|established|chartered)\b"),
    ("complete", r"\bcomplet(?:ed|ion)\b|\bbuilt\b|\bconstruct", r"completed|built|construction (?:finished|ended)|completion date", r"\bcompleted\b|\bbuilt\b"),
    ("death", r"\bdied\b|\bdeath\b", r"died|date of death", r"\bdied\b"),
]
KINDS = [(n, re.compile(a, re.I), re.compile(rf"(?:{b})[:\s]*", re.I), re.compile(c, re.I)) for n, a, b, c in KINDS]


def asked_kinds(query):
    daily = re.search(r"\bwhat time\b|\b(?:opening|business|trading) (?:hours|times?)\b|\bopen (?:on|at|until|today|now)\b", query, re.I)  # "what time does it open" asks for no year
    return [k for k in KINDS if k[1].search(query) and not (daily and k[0] == "open")]


def named_version(query):
    m = re.search(r"(?<![\w.\-/$])v?(\d{1,3}(?:\.\d{1,3}){1,2})(?![\w\-/]|\.\w)", re.split(r"\bas of\b", query)[0])
    return m and m[1]


def same_version(a, b):
    return re.sub(r"(?:\.0)+$", "", a) == re.sub(r"(?:\.0)+$", "", b)


def release_rows(page, query):
    """On a page that lists many releases with their dates, the first release of each series asked about: [(slice, unit number)]"""
    from .rank import units
    if not NEWEST.search(query) or not ASKS_RELEASE.search(query):
        return []
    found, limit = {}, as_of(query) or "9999"
    major = re.search(r"\b(\d+)\.x\b", query)
    exact = named_version(query)
    for s in page.slices:
        head, body = units(s)
        column = None
        if s.kind == "table":
            names = [c.strip() for c in (head[-2] if len(head) > 1 else "").strip("| ").split(" | ")]
            fits = [n for n, c in enumerate(names) if re.search(r"releas|\bdate\b|initial|first|launch", c, re.I) and not re.search(r"\bend|eol|support|latest|last|final|until|maint", c, re.I)]
            column = next((n for n in fits if re.search(r"initial|first|releas", names[n], re.I)), fits[0] if fits else None)
        for i, u in enumerate(body):
            if len(u) > 400 or UNFINISHED.search(u) or u.startswith("|") and s.kind != "table":
                continue
            v = VERSION.search(u)
            if s.kind == "table":
                cells = [c.strip() for c in u.strip("| ").split(" | ")]
                v = v or WHOLE.fullmatch(cells[0])
                dates = list(DATE.finditer(u))
                m = DATE.search(cells[column]) if column is not None and column < len(cells) else dates[0] if len(dates) == 1 and column is None else None
            else:
                m = DATE.search(u)
            if not v or not m or not (d := parse_date(m.group())):
                continue
            parts = v[1].split(".")
            if major and parts[0] != major[1]:
                continue
            if exact:
                if same_version(v[1], exact):
                    found.setdefault("exact", []).append((len(u), s, i))
                continue
            found.setdefault(tuple(parts[:2]), []).append((str(d), len(parts) > 2 and parts[2] != "0", s, i, u))
    if exact:
        return [min(found["exact"], key=lambda x: x[0])[1:]] if found else []
    if sum(map(len, found.values())) < 5 or len(found) < 2:
        return []
    if re.search(r"\bLTS\b", query):
        found = {k: v for k, v in found.items() if any("LTS" in x[4] for x in v)}
    first = {k: min(v, key=lambda x: (x[0], x[1])) for k, v in found.items()}
    out = sorted((x for x in first.values() if x[0] <= limit), key=lambda x: x[0], reverse=True)[wanted(query)]
    return [(x[2], x[3]) for x in out]


def release_line(page, query):
    """On the page of one release, the line that dates it: (slice, unit number)"""
    from .rank import MINOR, SUFFIX, units, words
    if not NEWEST.search(query) or not ASKS_RELEASE.search(query) or not re.search(r"\d\.\d|\breleas", page.title, re.I):
        return None
    limit, best = as_of(query), None
    main = set(words(page.title))
    for s in page.slices:
        if s.kind != "section" or SUFFIX.sub("", s.title) in MINOR:
            continue
        head = len(main & set(words(s.title))) >= .5 * max(1, len(set(words(s.title))))
        for i, u in enumerate(units(s)[1]):
            m = DATE.search(u)
            if not m or len(u) > 900 or not RELEASED.search(u) and str(parse_date(m.group())) != page.date and not (head and len(u) < 90) or UNFINISHED.search(u):
                continue
            day = str(parse_date(m.group()) or "")
            if limit and day > limit:
                continue
            value = 2 * bool(re.search(r"\brelease date\b|\bfinal\b|release team", u, re.I)) + head + 3 * (day.replace("-", "/") in page.url or day == page.date)
            if best is None or value > best[0]:
                best = (value, s, i)
    return best and best[1:]


def person(page):
    """True for a page about one person, by the way it opens."""
    from .rank import MINOR, SUFFIX
    start = "\n".join(s.content for s in page.slices[:25] if SUFFIX.sub("", s.title) not in MINOR)[:6000]
    return bool(re.search(r"\((?:[^()]{0,80}\b)?(?:born|b\.|bapti[sz]ed)\b|\([^()]{0,60}\b1\d{3}\b[^()]{0,30}[-–][^()]{0,40}\b[12]\d{3}\b[^()]{0,20}\)|\bwas born (?:on|in|at)\b", start)
                or any(s.kind == "table" and re.search(r"^\| (?:Born|Bapti[sz]ed) \|", s.content, re.M) for s in page.slices[:12]))


def subject(page):
    """What a page is about, from its title."""
    return re.split(r"\s+[-|–—:]\s+|\s*\(", page.title)[0]


def opening(page):
    """Where a page says what it is about, as in "Orr Bridge is a road bridge ...": (slice, unit number)"""
    from .rank import MINOR, SUFFIX, units, words
    about = set(words(subject(page)))
    for s in page.slices[:25]:
        if s.kind != "section" or SUFFIX.sub("", s.title) in MINOR:
            continue
        for i, u in [(i, u) for i, u in enumerate(units(s)[1]) if not u.startswith(("|", "- "))][:12]:
            m = re.search(r"\b(?:is|was|are|were) (?:an?|the|one|[A-Z][\w\-]+['’]s)\b", u[:400])
            if m and len(u) > 50 and about and len(about & set(words(u[:min(m.start(), len(subject(page)) + 40)]))) >= .5 * len(about):
                return s, i
    return None


PROPER = re.compile(r"[A-Z][\w'’\-]+(?: (?:of |the )?[A-Z][\w'’\-]+)+")


def telling(names):
    """The words that set a name apart: "spitzer" in "Spitzer Space Telescope"."""
    from .rank import words
    all_of_it = set(words(names))
    return all_of_it - set(words(BUILT.replace("|", " ") + " " + THINGS.replace("|", " "))) or all_of_it


def about_another(line, m, own):
    """True when the words found belong to some other thing named beside them: "after the Hubble Space Telescope (launched in 1990)"."""
    from .rank import words
    of = re.match(rf"\s*(?:of|for) (?:the )?({PROPER.pattern})", line[m.end():])
    if of and not own & set(words(of[1])):
        return True  # "in anticipation of the launch of the James Webb Space Telescope"
    before, after = line[max(0, m.start() - 60):m.start()], line[m.start():m.end() + 60]
    return bool(re.search(r"[\w)] ?\((?:\w+ )?$", before) or PROPER.search(before)) and not own & set(words(before + " " + after))


def fact_line(page, query):
    """The line that states the kind of fact asked for about the page's own subject: (slice, unit number)"""
    from .rank import MINOR, SUFFIX, units, words
    kinds = asked_kinds(query)
    if not kinds:
        return None
    about = set(words(subject(page)))
    ours = bool(about) and len(about & set(words(query))) >= .5 * len(about)
    names = phrases(query)  # "Statue of Liberty dedication year National Park Service": the page tells which of them is asked about
    main = max([n for n in names if about and len(about & set(words(n))) >= .5 * len(about)] or names, key=len, default="")
    by_name = not ours and " " in main and bool(about & set(words(query))) and page.text[:60_000].lower().count(main.lower()) >= 3  # "Facts & Figures About the Bridge", on the bridge's own site
    ours = ours or by_name
    someone = kinds[0][0] == "birth" and person(page)
    kinds = [k for k in kinds if k[0] == "birth"] if someone else [k for k in kinds if k[0] != "birth"]
    told = set(words(query)) - set(words("name namesake named origin birth year date born history who"))
    if not ours and not someone:  # "the strait between X and Y": the page is not called that, but may say whom it is named after
        kinds = [k for k in kinds if k[0] == "name" and len(told & set(words(page.title + " " + page.text[:20_000]))) >= .6 * len(told)]
    if not kinds:
        return None
    best, seen, own = None, 0, telling(subject(page))
    named = telling(re.sub(r"\b[A-Z]{3,}\b", "", main)) if ours and not someone and not described(query) else set()
    if by_name:
        named = named | set(words(main.split()[-1]))
    elsewhere = named and (by_name or not named & set(words(page.title)))  # "Missions" is not a page about Spitzer, so the line itself has to name it
    lead = opening(page)
    kin = own | set(words(query)) | (set(words(units(lead[0])[1][lead[1]][:300])) if lead else set(words(page.text[:600])))
    for s in page.slices:
        if SUFFIX.sub("", s.title) in MINOR or re.search(r"\b(?:references|see also|external links|bibliography|further reading|notes)\b", s.title, re.I):
            continue
        for i, u in enumerate(units(s)[1]):
            seen += 1
            for rank, (kind, _, label, said) in enumerate(kinds):
                dated = kind in ("name", "design") or bool(YEAR.search(u))
                if not dated or len(u) > 900 or elsewhere and not named & set(words(u)):
                    continue
                value = 0
                if s.kind == "table":
                    cells = u.strip("| ").split(" | ")
                    if len(cells) > 1 and label.fullmatch(cells[0].strip()):
                        value = 4
                elif (m := said.search(u)):
                    near = kind in ("name", "design") or bool(YEAR.search(u[max(0, m.start() - 90):m.end() + 90]))
                    value = 2 * near + (len(about & set(words(u))) >= .5 * len(about)) + bool(kind == "name" and re.search(r"(?:after|for|of) (?:the |its )?(?:[\w\-]+ ){0,5}[A-Z]", u[m.start():]))
                    if not someone and about_another(u, m, own | named):
                        value -= 1.5
                    if kind == "name" and (other := re.match(r"The ([a-z]+) (?:is|was) ", u)) and not set(words(other[1])) & kin:
                        value -= 2.5  # "The constellation is named after ..." in a booklet on a telescope
                value -= rank * .5 + min(1, seen / 400)
                if value >= 1 and (best is None or value > best[0]):
                    best = (value, s, i)
    return best and best[1:]


def dated_lines(page, query, dates):
    """The page's own line for each release and day asked about: [(slice, unit number)]"""
    from .rank import units
    out = []
    for cycle, day in dates:
        exact, number, best = written(day), re.compile(rf"(?<![\d.]){re.escape(cycle)}(?!\d|\.[1-9])"), None
        when = written(day, 1)
        titled = bool(number.search(page.title))
        for s in page.slices:
            if not when.search(s.content):
                continue
            for i, u in enumerate(units(s)[1]):
                if not when.search(u) or len(u) > 900 or u.startswith("|") and s.kind != "table":
                    continue
                value = bool(exact.search(u)) + 3 * bool(number.search(u)) + 2 * bool(number.search(s.title)) + titled + bool(RELEASED.search(u)) - 2 * bool(UNFINISHED.search(u) and s.kind != "table") - len(u) / 900
                if value > 1.5 and (best is None or value > best[0]):
                    best = (value, s, i)
        if best:
            out.append(best[1:])
    return out


def key_lines(page, query, dates=()):
    """The lines that answer directly, or [] when the question asks for no fact of a known kind."""
    exact = named_version(query)
    if lines := dated_lines(page, query, [d for d in dates if not exact or d[0].count(".") and exact.startswith(d[0])]):
        return lines
    if rows := release_rows(page, query):
        return rows
    line = release_line(page, query) or fact_line(page, query)
    return [line] if line else []


# ---------- "the architect who designed X": the person is on X's page, the birth year on the person's own ----------
PERSON = r"((?:[A-Z][\w'’\-]*\.?|[A-Z]\.(?: ?[A-Z]\.)*)(?: (?:(?:de|van|von|da|di|del|la|le|der|den|bin|ibn) ){0,2}(?:[A-Z][\w'’\-]+|[A-Z]\.)){1,3})"
WHO = {
    "name": [rf"\b(?:(?:(?:re)?named|name) (?:\w+ )?(?:after|for|in hono[u]?r of|from|comes from)|(?:re)?named (?:[\w'’\-]+ ){{1,6}}(?:after|in hono[u]?r of))\b[^.;\n]{{0,90}}?\b{PERSON}", rf"{PERSON}(?:,[^.,]{{0,60}},)? (?:\w+ )?gave (?:the \w+ |it )?(?:his|her|its) name"],
    "make": [rf"\b(?:invented|created|founded|established|built|composed|written|painted|discovered) (?:\w+ ){{0,3}}by\b[^.;\n]{{0,60}}?\b{PERSON}", rf"^\| (?:Inventors?|Creators?|Founders?|Founded by|Discovered by|Composers?|Artists?) \| {PERSON}", rf"\b(?:inventor|creator|founder|composer|discoverer) (?:was )?{PERSON}", rf"{PERSON}(?:,[^.,]{{0,60}},)? (?:was (?:the|its) (?:original )?(?:inventor|creator|founder)|(?:invented|founded|discovered) (?:the|it))"],
    "design": [rf"\b(?:designed|design) (?:\w+ ){{0,2}}by\b[^.;\n]{{0,60}}?\b{PERSON}", rf"^\| (?:Architects?|Architect\(s\)|Designers?|Designed by) \| {PERSON}", rf"\b(?:architect|designer|sculptor) (?:was )?{PERSON}", rf"{PERSON}(?:,[^.,]{{0,60}},)? (?:was (?:the|its) (?:original )?(?:architect|designer)|designed (?:the|it))"],
}


# "the longest river in Iceland": a thing described and not named, which the pages found do name
MOST = r"(?:(?:second|third)[- ])?(?:longest|largest|biggest|highest|tallest|deepest|oldest|smallest|widest|busiest|heaviest|brightest|(?:north|south|east|west)ernmost)"
DESCRIBED = re.compile(rf"\b((?i:{MOST})) ((?:[a-z][\w\-]* ){{1,5}}?)(?:in|within|of|on|inside) (?:the )?([A-Z][\w'’\-]*(?: [A-Z][\w'’\-]*)*|world\b)")
TITLE = r"((?:[A-Z][\w'’\-]+)(?: (?:(?:of|the|de|la|du) ){0,2}[A-Z][\w'’\-]+){0,3})"


def described(query):
    """(superlative, what sort of thing, where) when a question describes a thing by being the most in its place, or None."""
    m = DESCRIBED.search(query)
    sort = m and next((w for w in reversed(m[2].split()) if w not in ("located", "lying", "situated", "lies", "that", "entirely", "wholly", "completely")), None)
    return (m[1].lower(), sort, m[3]) if sort else None


def which_thing(texts, query):
    """The name that most texts give to the thing a question describes."""
    asked = described(query)
    if not asked:
        return None
    most, sort, place = asked
    claim = rf"(?:the |{re.escape(place)}['’]s )(?:[\w\-]+ and )?{most}\b(?: and [\w\-]+)?(?: [\w\-]+){{0,2}}? {re.escape(sort)}\b"
    forms = [re.compile(rf"\b(?:The )?{TITLE}(?:,[^,.\n]{{0,60}},| \([^()\n]{{0,80}}\))? (?:is|was|remains) (?:[a-z][\w\-]* ){{0,3}}(?i:{claim})"),
             re.compile(rf"(?i:{claim})[^.,;\n]{{0,60}}?(?: is| was|,|:) (?:the )?{TITLE}")]
    votes = {}
    for t in texts:
        got = set()
        for form in forms:
            for m in form.finditer(t):
                around = t[max(0, m.start() - 60):m.end() + 100]  # said about this place, not about another one
                name = re.sub(r"^(?:The|At|In|But|And|With) ", "", m[1])
                if (place == "world" or place.lower() in around.lower()) and name.lower() not in (place.lower(), sort.lower(), "it", "this", "that", "they", "he", "she", "there", "here", "which", "these", "its"):
                    got.add(name)
        for name in got:
            votes[name] = votes.get(name, 0) + 1 + .5 * (sort.lower() in name.lower())
    return max(votes, key=votes.get) if votes else None


# "Dr. Parker" and "Scotsman Alexander Mackenzie": what stands before the name is not part of it
TITLED = re.compile(r"^(?:(?:Dr|Mr|Mrs|Ms|Prof|Professor|Sir|Dame|Lord|Lady|Captain|Colonel|General|Admiral|President|Rev|[A-Z][a-z]+(?:man|woman|ish|ian|ean))\.? )+(?=[A-Z])")


def asks_about_someone(query):
    """The kind of link to a person a question makes when it wants their birth without naming them, or None."""
    if not re.search(r"\bbirth|\bborn\b", query, re.I):
        return None
    made = re.search(r"\b(?:founders?|inventors?|creators?|composers?|painters?|authors?|discoverers?|founded|invented|created|composed|wrote|written|painted|discovered)\b", query, re.I)
    return next((k[0] for k in KINDS if k[0] in WHO and k[1].search(query)), "make" if made else None)


NOT_PEOPLE = re.compile(r"\b(?:The|New|World|North|South|East|West|Old|Great|Lake|Sea|Ocean|Island|Islands|Mountain|Mountains|Fort|City|County|Company|Bridge|Tower|Museum|University|Street|River|Park|House|Center|Centre|National|United|American|British|French|Secretary|Minister|Governor)\b")


def someone(pages, query, kind, thing=""):
    """The person most pages name in that role. `thing` is the name of what the question only describes."""
    from .rank import words
    votes, asked = {}, set(words(query))
    known = asked | set(words(thing))
    roles = set(re.findall(r"\b(?:sculptor|architect|engineer|designer|explorer|inventor|founder|surveyor|astronomer|physicist|chemist|composer|painter|king|queen)\b", query.lower()))  # "the sculptor Ada Quill" fits the question better than some other name
    for p in pages:
        about = set(words(subject(p)))
        ours = 1 + 2 * bool(about and about <= known)
        text = "\n".join(s.content for s in p.slices[:60])[:60_000]
        got = {}
        for n, pattern in enumerate(WHO[kind]):
            for m in re.finditer(pattern, text, re.M):
                # "in honour of the British Secretary of State, Sir George Murray": the first name there may be a post
                rest = [m[1]] + [x[1] for x in re.finditer(PERSON, re.split(r"[.;\n](?:\s|$)", text[m.end(1):m.end(1) + 120])[0])] if n == 0 and NOT_PEOPLE.search(m[1]) else [m[1]]
                who = next((w for x in rest if " " in (w := TITLED.sub("", re.sub(r"['’]s$", "", x).strip())) and not set(words(w)) <= asked and not NOT_PEOPLE.search(w)), None)
                if not who:
                    continue
                around = len(known & set(words(text[max(0, m.start() - 120):m.end() + 60])))
                called = any(w in roles for w in re.findall(r"[a-z]+", text[max(0, m.start(1) - 25):m.start(1)].lower())) or m[0].startswith("| ")
                shares = kind == "name" and bool(set(words(who)) & (set(words(thing)) or about))  # Murray River: George Murray, and not someone a street in a town on it is named after
                got[who] = max(got.get(who, 0), (1 + .1 * around ** 2) * (1 + called) * (1 + 2 * shares))
        for who, v in got.items():
            votes[who] = votes.get(who, 0) + ours * v
    return max(votes, key=votes.get) if votes else None
