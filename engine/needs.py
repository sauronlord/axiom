"""What a line of work needs from a page, as kinds of facts: a buyer needs unit prices, free allowances and billing rules.

One word match is not enough to choose them, since "price" stands on every line of a price page. So each need is looked for
by the shape of its facts, and the first part offered covers as many different needs as fit."""
import re
from urllib.parse import unquote, urlsplit

from .page import tokens
from .rank import MINOR, SUFFIX, closed, cut, join, role_kind, short_name, subject_of, units, words

MONEY = r"(?:[$€£₹]\s?\d|\b\d[\d.,]*\s?(?:USD|EUR|GBP|cents)\b)"
AMOUNT = r"\b\d[\d.,]*\s?(?:[KMGT]i?B|[km]?bytes?|bits|characters|gibibytes?|mebibytes?|vCPUs?)\b"
NEEDS = {
    "finance": {
        "rate": MONEY + r"[^|\n]{0,40}?(?:/|\bper\b|\beach\b|\bevery\b|\bfor (?:each|every)\b|%)|\bper\b[^\n]*" + MONEY,
        "free": r"\bfree\b|\bincluded?\b|\bincludes\b|\ballowance\b|[$€£]0(?![\d.])",
        "fee": r"\bmonth|\bannual|\byear|\bseat\b|\bper user\b|/user|\bplan\b|\bsubscription\b|\bminimum\b|/mo\b",  # beside a sum of money
        "rule": r"\b(?:is|are|be|get|you.ll be|we) (?:only )?(?:billed|charged?|bill|prorated|rounded)\b|\brounded (?:up|to)\b|\bpro-?rated\b|\boverages?\b|\bminimum (?:charge|commitment|monthly)\b|\broll over\b|\bin advance\b|\bin arrears\b|\bno charge\b",
    },
    "engineering": {
        "memory": r"\b(?:memory|RAM)\b",
        "time": r"\b(?:time-?outs?|duration|(?:CPU|execution|run|response|startup|start) ?time|time limit|retention|(?:seconds?|minutes?|ms|hours?|days?) (?:maximum|limit))\b|\b\d+\s?(?:seconds?|minutes?|min|ms|hours?|s)\b",
        "together": r"\b(?:concurren\w+|simultaneous\w*|parallel\w*|connections?|instances?)\b",
        "rate": r"\bper (?:second|minute|hour|day)\b|/\s?(?:s|sec|second|min|minute|hour|day)\b|\b(?:rate limit\w*|throughput|RPS|QPS|TPS|requests)\b",
        "size": r"\b(?:sizes?|payload|body|length|storage|disk)\b|" + AMOUNT,
        "count": r"\b(?:maximum number|number of|max(?:imum)?|up to|at most|per (?:account|project|organi[sz]ation|region|user|database|workspace|app(?:lication)?))\b",
    },
    "security": {
        "apart": r"\b(?:isolat\w+|sandbox\w*|micro-?VMs?|Firecracker|gVisor|(?:multi|single)-?tenan\w+|hypervisor|separate (?:process|account|network)\w*)\b",
        "rest": r"\b(?:at[- ]rest|AES-?\d+|customer-managed|KMS|bring your own key|encrypts? (?:all |your )?(?:data|files|storage|disks?|volumes?|customer))\b",
        "moving": r"\b(?:in[- ]transit|TLS|HTTPS|mTLS|WireGuard)\b",
        "who": r"\b(?:IAM|least[- ]privilege|role-based|RBAC|permissions?|SSO|SAML|MFA|(?:two|multi)-factor|2FA|access controls?|service accounts?|API keys?|execution role|authenticat\w+)\b",
        "proof": r"\b(?:SOC ?[123]|ISO(?:/IEC)? ?27\d+|PCI(?:[- ]DSS)?|HIPAA|GDPR|FedRAMP|penetration test\w*|certifi\w+)\b",
        "duty": r"\b(?:shared responsibility|responsib\w+ for|patch(?:es|ed|ing)?|vulnerabilit\w+|bug bounty|audit logs?|incident response|breach\w*)\b",
    },
}
NEEDS = {role: {k: re.compile(p, re.I) for k, p in of.items()} for role, of in NEEDS.items()}
SAYS_MORE = {"rate": 1, "count": .5, "memory": 1.3, "time": 1.2, "size": 1.2, "together": 1.2, "rest": 1.3, "apart": 1.3}  # how much each kind of fact tells, against 1 for the others
CALL = re.compile(r"\b(?:[A-Z][a-z]+){2,}\b")  # ListShards: how often one operation may be called matters less than how large a record may be
KINDS = ("finance", "engineering", "security")  # the first lines of rank.ROLES
CALLED = {"finance": "Prices", "engineering": "Limits", "security": "Protection"}
TYPE = {"finance": re.compile(r"\b(?:pric\w+|billing|plans?|costs?|fees?|rates?)\b", re.I),
        "engineering": re.compile(r"\b(?:limits?|quotas?|limitations?|constraints?|rate limiting|allowances?|specifications?|specs)\b", re.I),
        "security": re.compile(r"\b(?:security|securing|secure|complian\w+|encrypt\w+|data protection|isolation|trust|tenan\w+)\b", re.I)}
BOUND = re.compile(r"\b(?:limit\w*|max(?:imum)?|min(?:imum)?|up to|at most|no more than|quota\w*|exceed\w*|default\w*|cannot|within|allow(?:s|ed)?)\b", re.I)
EXAMPLE = re.compile(r"\bexamples?\b|\bscenario|\buse case|\bsuppose\b|\bfor instance\b|\bcalculat|\bcase study|\bfrequently bought|\bcompares? (?:to|with) other|\bvs\b|\balternatives?\b|\bcompetitor", re.I)
WORKED = re.compile(r"\bexample\b|\bsuppose\b|\bwould (?:cost|be|pay)\b|\b(?:total|subtotal)\b[^\n]*" + MONEY + r"|\s[*x×]\s?[$€£(]|" + MONEY + r"[\d.,]*\s?[*x×=]|\)\s?[*/]|\d\s?[*×]\s?\d", re.I)
CODE = re.compile(r"^\s*(?:[>{}`\[\]$#]|```|</?\w)|^[\w.\-\"']+\s?[:=]\s*[\w.\"'{\[-]*,?$|^\s*(?:gcloud|curl|aws|npm|kubectl|docker|git|const|let|import|export|resource)\b|\{\{|=>|\);?$|\s--[a-z][\w-]+")
STEP = re.compile(r"^(?:\d+\.|[-*])?\s*(?:In the|Go to|Click|Select|Open the|Navigate|Enter|Run|Replace|Choose|Locate|Set up|Copy|Paste)\b")
POINTER = re.compile(r"^\W*(?:for (?:more|further|additional) (?:information|details)|see|learn (?:more|how)|read (?:more|about)|to learn|refer to)\b", re.I)


UNIT_PRICE = re.compile(MONEY + r"[\d.,]*\s?(?:/|per )\s?[a-z]", re.I)
PRICED = re.compile(r"\b(?:prices?|costs?|rates?|charges?|fees?)\b[^.|\n]{0,40}\b(?:is|are|of|:)\s[^.|\n]{0,12}" + MONEY + r"[^|\n]*\bper\b", re.I)  # "The monthly request price is $0.20 per one million requests", also where an example says so


def met(kind, unit, head="", limits=False):
    """Which needs a sentence or a row of a table meets."""
    unit = unit[:1200]
    if kind != "security" and not re.search(r"\d", unit) and not (kind == "finance" and head == "" and NEEDS[kind]["rule"].search(unit)):
        return set()
    if kind == "engineering" and not limits and not BOUND.search(head + " " + unit):
        return set()
    out = {k for k, p in NEEDS[kind].items() if p.search(unit)}
    if kind == "finance" and "fee" in out and not re.search(MONEY, unit):
        out.discard("fee")
    if head:
        out |= {k for k, p in NEEDS[kind].items() if k not in out and p.search(head[:400] + " " + unit)} if kind != "finance" or re.search(MONEY, unit) else set()
    return out


def whole_line(lines, i):
    """A sentence that the page breaks over several lines, or that opens a short list: (first, last)"""
    a = b = i
    while a > 0 and i - a < 3 and (re.match(r"(?:After that|Above that|Beyond that|Thereafter)\b", lines[a].lstrip()) or re.match(r"[a-z(]", lines[a].lstrip())) and (lines[a].lstrip()[0].isupper() or not re.search(r"[.!?:]$", lines[a - 1])):
        a -= 1
    while b + 1 < len(lines) and b - i < 3 and not re.search(r"[.!?:;]\W*$", lines[b]) and re.match(r"[a-z(]|\[[^\]]*\]\(", lines[b + 1].lstrip()):
        b += 1
    if b + 1 < len(lines) and re.match(r"(?:After that|Above that|Beyond that|Thereafter)\b", lines[b + 1].lstrip()):
        b += 1
    if lines[b].rstrip().endswith(":"):
        while b + 1 < len(lines) and b - i < 5 and re.match(r"\s*[-*•] ", lines[b + 1]) and len(lines[b + 1]) < 160:
            b += 1
    return a, b


def worth_of(needs, seen, fade):
    return sum(SAYS_MORE.get(k, 1) * fade ** seen.get(k, 0) for k in needs)


def table_part(kind, s, room, limits):
    """(needs met, slice) for a table: all of it when it is short, else the rows that meet the most different needs."""
    head, body = units(s)
    top = " ".join(head)
    said = lambda u: " ".join(u.strip().strip("|").split("|")[1:])
    of = [met(kind, u, top, limits) if kind == "security" or re.search(r"(?<![\w./])\d|[$€£]\d", said(u)) else set() for u in body]  # a row whose values are missing says nothing
    every = set().union(*of) if of else set()
    if not every or not body:
        return set(), None
    if s.tokens <= room and len(body) <= (14 if kind == "finance" else 9) and sum(not re.search(r"\w", said(u)) for u in body) <= .3 * len(body):
        return every, s
    size, rows, seen, left, best = [tokens(u) for u in body], [], {}, room - tokens("\n".join(head)), 0
    while len(rows) < 12:
        free = [n for n, x in enumerate(of) if x and n not in rows and size[n] <= left]
        if not free:
            break
        gain = {n: (worth_of(of[n], seen, .5) + .1) * (.4 if kind == "engineering" and CALL.search(body[n].strip("| ").split(" | ")[0]) else 1) / (size[n] + 25) ** .5 for n in free}
        n = max(gain, key=gain.get)
        best = best or gain[n]
        if len(rows) > 3 and gain[n] < .12 * best:
            break
        rows.append(n)
        left -= size[n]
        for k in of[n]:
            seen[k] = seen.get(k, 0) + 1
    return (set(seen), cut(s, 0, picks=sorted(rows))) if rows else (set(), None)


def overlap(x, y):
    (a, b), (c, d) = map(int, x.split("-")), map(int, y.split("-"))
    return a <= d and c <= b


def digest(page, kind, room=640):
    """(needs met, one part of the page that meets them) or (none, None). The same for every question, so it is kept with the page."""
    kept = page.__dict__.setdefault("digests", {})
    if (kind, len(page.slices)) not in kept:
        kept[kind, len(page.slices)] = make(page, kind, room)
    return kept[kind, len(page.slices)]


def make(page, kind, room):
    typed = bool(TYPE[kind].search(page.title + " " + re.sub(r"[-_/.]", " ", page.url.split("//", 1)[-1])))
    parts, had = [], []
    for at, s in enumerate(page.slices):
        name = SUFFIX.sub("", s.title)
        if name in MINOR or s.kind not in ("table", "section"):
            continue
        own = bool(TYPE[kind].search(name))
        fit = (1.25 if own else 1) * (.25 if EXAMPLE.search(name) else 1) * (1 - .35 * at / len(page.slices))
        if s.kind == "table":
            head, body = units(s)
            labels = {u.strip("| ").split(" | ")[0].strip().lower() for u in body}
            if WORKED.search(s.content) and kind == "finance":
                fit *= .15  # a bill worked out for a made-up customer is not the price list
            if any(h == head and len(labels & l) >= .5 * len(labels) for h, l in had):
                continue  # the same table for another region or example
            needs, p = table_part(kind, s, .62 * room, typed or own)
            if p:
                had.append((head, labels))
                parts.append(((.7 if kind == "security" else 1.3) * fit * (1 + .04 * min(10, len(units(p)[1]))), needs, p, at))
            continue
        lines, code = units(s)[1], False
        entry = [bool(re.match(r"\s*[-+*•]\s", u)) and not re.search(r"\d|[.:;,]", u) and len(u) < 90 for u in lines]  # bullets that name other pages: "+ Compliance validation for Amazon S3"
        for i, u in enumerate(lines):
            if u.lstrip().startswith("```"):
                code = not code
                continue
            size = tokens(u)
            if code or u.startswith(("|", "[Image:")) or size < 6 or size > 160 or CODE.search(u) or STEP.match(u) or u.rstrip().endswith("?"):
                continue
            needs = met(kind, u, "", typed and own)
            if needs:
                worth = (max(1, fit) if kind == "finance" and PRICED.search(u) and not re.search(r"[=×*]", u) else fit * (.12 if WORKED.search(u) and kind == "finance" else 1)) * (.35 if POINTER.match(u) else 1)
                worth *= .5 if len(re.findall(r"\]\(", u)) and len(re.sub(r"\[[^\]]*\]\([^)]*\)", "", u)) < .4 * len(re.sub(r"\]\([^)]*\)", "]", u)) else 1  # little but a link
                worth *= .5 if re.match(r"[-*]?\s*(?:This|These|It|They|If|However|Also|Similarly|When)\b", u) else 1  # leans on what stands before it
                worth *= .15 if kind == "security" and entry[i] and sum(entry[max(0, i - 2):i + 3]) > 2 else 1
                p = cut(s, *whole_line(lines, i))
                if p.tokens <= 170:
                    parts.append((worth, needs, p, at))
    if kind == "finance" and not any("rate" in x[1] and x[0] > .5 for x in parts):  # prices filled in by a script: only the worked examples still name them
        parts = [(.6 * (1 - .35 * x[3] / len(page.slices)), *x[1:]) if x[2].tokens < 60 and UNIT_PRICE.search(x[2].content) else x for x in parts]
    picked, seen, left, told = [], {}, room, set()
    parts = [(*x, set(words(x[2].content))) for x in parts]
    while parts and len(picked) < 11:
        def gain(x):  # another price counts as long as it is the price of something not yet named
            return x[0] * worth_of(x[1], seen, .55) * (.15 + len(x[4] - told) / (len(x[4]) or 1)) / (x[2].tokens + 40) ** .3
        ok = [x for x in parts if x[2].tokens <= left]
        x = max(ok, key=gain, default=None)
        if x is None or picked and gain(x) < .05 * first:
            break
        first = gain(x) if not picked else first
        picked.append(x)
        a, _, b = x[2].slice_id.partition("~")
        parts = [y for y in parts if y is not x and not (y[2].kind == "section" and y[2].slice_id.partition("~")[0] == a and overlap(y[2].slice_id.partition("~")[2], b))]
        left -= x[2].tokens + 6
        told |= x[4]
        for k in x[1]:
            seen[k] = seen.get(k, 0) + 1
    if not picked:
        return set(), None
    runs = [(x[0], next(s for s in page.slices if s.slice_id == x[2].slice_id.partition("~")[0]), *map(int, x[2].slice_id.partition("~")[2].split("-"))) for x in picked if x[2].kind == "section"]
    out = [(x[3], -1, x[2]) for x in picked if x[2].kind == "table"]
    place = {s.slice_id: n for n, s in enumerate(page.slices)}
    out += [(place[s.slice_id], a, cut(s, a, b)) for _, s, a, b in closed(runs, 30)]
    out = [p for *_, p in sorted(out, key=lambda x: x[:2])]
    part = join(out) if len(out) > 1 else out[0]
    part.title = f"{CALLED[kind]}: {short_name(picked[0][2].title, 60)}"
    return set(seen), part


def kind_of(role):
    """finance, engineering, security, or None for a role whose needs we cannot name."""
    n = role_kind(role)
    return KINDS[n] if n is not None and n < len(KINDS) else None


# ---------- which pages of the maker to look for ----------
ASK = {"finance": ("pricing", "free tier included usage billing"),
       "engineering": ("limits and quotas", "maximum memory timeout size concurrency limits"),
       "security": ("security overview", "data encryption isolation permissions compliance")}
PLAIN = re.compile(r"(?:docs?|documentation|guides?|platform|references?|about|latest|dg|dev|dev(?:eloper)?s?|\w*guide|manual|products?|overview|general|index|current|stable|concepts?|learn|details|resources|help|kb|articles?|features?|users?|admin|services?|main|topics?|get|started|introduction|v\d[\d.]*|en|us|and|the|of|for|page|home|account|management|best|practices|center|model|design|whitepaper|legal|policies|policy|measures|company)$", re.I)
ASIDE = re.compile(r"/(?:\w*blogs?|news|newsroom|whats-new|press(?:-releases)?|events?|posts?|answers|questions|community|changelog|customers|case-studies|templates|insights|webinars|llms(?:-full)?\.txt|tutorials?|errors?|compare|alternatives?|faqs?|intro-to-\w+|resources/more|privacy(?:-policy|-notice)?|terms(?:-of-\w+)?|cookies?|legacy|old-docs|archive)(?:/|$)|[-/]vs[-/]|/(?:best|cheapest|top)-", re.I)
ASIDE_HOST = re.compile(r"(?:\w*blogs?|\w*community|forums?|discuss|support|answers|repost|status)\.", re.I)


def spaced(segment):
    """"ServiceQuotas.html" and "service-quotas" as words."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|[-_+.]", " ", re.sub(r"\.(?:html?|md|aspx?|php)$", "", segment, flags=re.I))


OTHER_LIMITS = re.compile(r"\b(?:spend\w*|consumption|budget|costs?|billing|payouts?|expense)\b", re.I)  # a limit on money is no limit of the product


def kind_of_page(url, kind, query):
    """How well an address fits "the maker's page on this subject, for the whole product": 1 for /run/quotas, less for /run/docs/configuring/jobs/memory-limits, 0 for others."""
    segments = [x for x in unquote(urlsplit(url).path).split("/") if x and not re.fullmatch(r"index\.\w+|[a-z]{2}(?:[-_][a-z]{2})?", x, re.I)]
    last = [spaced(x) for x in segments[-2:]]
    if not any(TYPE[kind].search(x) for x in last) or kind == "engineering" and last and OTHER_LIMITS.search(last[-1]):
        return 0
    before = {w for x in segments[:-2] for w in re.findall(r"[^\W_]*[^\W\d_][^\W_]*", spaced(x)) if not TYPE[kind].search(w) and not PLAIN.match(w)}
    asked = set(words(query)) | {w for x in re.findall(r"[^\W_]+", query) for w in words(x)}
    extra = {w for x in last for w in re.findall(r"[^\W_]*[^\W\d_][^\W_]*", x) if not TYPE[kind].search(w) and not PLAIN.match(w) and not set(words(w)) <= asked}
    before = {w for w in before if not set(words(w)) <= asked}
    return max(.2, 1 - .45 * len(extra) - .04 * min(5, len(before)))


def aside(url):
    """True for a maker's posts, comparisons and archives, which are not its standing word on the product."""
    u = urlsplit(url)
    return bool(ASIDE.search(u.path) or ASIDE_HOST.match(u.hostname or ""))


def links_to(pages, kind, query, known):
    """The maker's own pages of this kind that its other pages link to, best first: [address]"""
    found = {}
    for p in pages:
        for u, text in p.links:
            u = u.split("?")[0]
            if urlsplit(u).scheme == "https" and u not in known and not aside(u) and (k := kind_of_page(u, kind, query)) >= .55:
                found[u] = max(found.get(u, 0), k + .3 * names_product(u, text, query))
    return sorted(found, key=lambda u: (-found[u], len(u)))


def names_product(url, title, query):
    """Whether an address or a title has the whole name of the product: "Google Pub/Sub" is on /pubsub/quotas."""
    name = [w for w in re.findall(r"[^\W_]+", subject_of(query)) if w[0].isupper() or w[0].isdigit()][1:]  # without the maker
    path = urlsplit(url).path
    whole = "".join(name).lower()
    return len(whole) > 3 and whole in re.sub(r"[\W_]", "", (path + " " + title).lower()) or set(words(" ".join(name))) <= set(words(" ".join(map(spaced, path.split("/"))) + " " + title))
