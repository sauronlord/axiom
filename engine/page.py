"""Turns a page into small addressable slices, without its hidden text."""
import asyncio
import datetime as dt
import io
import json
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .safety import clean, is_order, scrub

MAX_TOKENS = 900          # a longer section is split at paragraph ends
INLINE_TABLE = 250        # a small table also stays inside its section


def tokens(text):
    return (len(text) + 3) // 4


@dataclass
class Slice:
    slice_id: str
    kind: str
    title: str
    content: str

    @property
    def tokens(self):
        return tokens(self.content)


@dataclass
class Page:
    url: str
    title: str = ""
    date: str | None = None
    slices: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    superseded_by: str | None = None
    links: list = field(default_factory=list)
    text: str = ""
    raw: str = ""  # everything a plain fetch would hand the agent
    signals: dict = field(default_factory=dict)

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k not in ("ranked", "long_lines")}  # what rank_all keeps is large and of no use in another process

    def warn(self, code, detail):
        w = {"code": code, "detail": detail[:300]}
        if w not in self.warnings:
            self.warnings.append(w)


# ---------- dates ----------
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_M = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE = re.compile(rf"(\d{{4}})-(\d\d?)-(\d\d?)|(\d\d?)(?:st|nd|rd|th)?\s+{_M},?\s+(\d{{4}})|{_M}\s+(\d\d?)(?:st|nd|rd|th)?,?\s+(\d{{4}})", re.I)
RAISED = re.compile(r"\s*[-−–+±]?(?:\d{1,3}|[a-z])\s*")  # a power, not the "st" of "21st"
LABEL = re.compile(r"\b(?:last\s+(?:updated|modified|reviewed|revised|changed)|updated|modified|revised|published|posted|issued|date)\b(?:\s+on)?\s*[:\-–]?\s*", re.I)


def parse_date(s):
    m = DATE.search(s or "")
    if not m:
        return None
    g = m.groups()
    try:
        if g[0]:
            d = dt.date(int(g[0]), int(g[1]), int(g[2]))
        elif g[3]:
            d = dt.date(int(g[5]), MONTHS[g[4].lower()], int(g[3]))
        else:
            d = dt.date(int(g[8]), MONTHS[g[6].lower()], int(g[7]))
    except ValueError:
        return None
    # A date in the future is an effective date, not the day the page changed.
    return str(d) if dt.date(1990, 1, 1) <= d <= dt.date.today() + dt.timedelta(days=1) else None


def _ld(node, key):
    if isinstance(node, dict):
        if isinstance(node.get(key), str):
            yield node[key]
        for v in node.values():
            yield from _ld(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _ld(v, key)


def find_date(soup, text):
    metas = {}
    for m in soup.find_all("meta"):
        k = (m.get("property") or m.get("name") or m.get("itemprop") or "").lower()
        metas.setdefault(k, m.get("content") or "")
    ld = []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            ld.append(json.loads(s.string or ""))
        except ValueError:
            pass
    for keys, prop in ((("article:modified_time", "og:updated_time", "last-modified", "dcterms.modified", "datemodified"), "dateModified"),
                       (("article:published_time", "dcterms.date", "dc.date", "date", "pubdate", "datepublished"), "datePublished")):
        for v in [metas.get(k) for k in keys] + list(_ld(ld, prop)):
            if d := parse_date(v):
                return d
        labels = []
        edges = text if len(text) < 6000 else text[:3000] + " \n " + text[-2000:]  # dates deeper in are usually examples
        for m in LABEL.finditer(edges):
            is_mod = not re.match(r"published|posted|issued|date", m.group(), re.I)
            if is_mod == (prop == "dateModified"):
                near = edges[m.end():m.end() + 30]
                hit = DATE.search(near)
                if hit and hit.start() < 12 and (d := parse_date(near)):
                    labels.append(d)
        if labels:
            return max(labels) if prop == "dateModified" else labels[0]
    for t in soup.find_all("time")[:1]:
        if d := parse_date(t.get("datetime") or t.get_text(" ")):
            return d
    return None


# ---------- hidden text ----------
RULE = re.compile(r"([^{}@]+)\{([^{}]*)\}")
PANEL = re.compile(r"accordion|collaps|tab|panel|dropdown|expand|toggle|details|faq|modal|slide", re.I)
SR = re.compile(r"\b(?:sr-only|visually-hidden|screen-reader(?:-text)?|visuallyhidden)\b")
NAMED = {"white": "ffffff", "black": "000000"}


def _css(s):
    out = {}
    for part in (s or "").lower().split(";"):
        k, _, v = part.partition(":")
        out[k.strip()] = v.replace("!important", "").strip()
    return out


CLEAR = re.compile(r"(?:rgb|hsl)a?\([^)]*[,/]\s*0*(?:\.0+)?%?\s*\)")  # fully see-through


def _clear(v):
    m = CLEAR.fullmatch(v)
    return v == "transparent" or bool(m) and ("/" in v or v.count(",") == 3)


def _colour(v):
    v = NAMED.get(v, v)
    m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return h if len(h) == 6 else "".join(c * 2 for c in h)
    m = re.match(r"rgba?\((\d+)[ ,]+(\d+)[ ,]+(\d+)", v)
    return "%02x%02x%02x" % tuple(min(255, int(x)) for x in m.groups()) if m else None


def hides(st):
    """'soft' for ways normal pages fold content, 'hard' for ways that only deceive."""
    num = lambda k: (lambda m: float(m.group()) if m else None)(re.match(r"-?[\d.]+", st.get(k, "")))
    if num("font-size") == 0 or num("opacity") == 0 or _clear(st.get("color", "")):
        return "hard"
    if any((num(k) or 0) <= -500 for k in ("left", "top", "right", "text-indent", "margin-left", "margin-top")):
        return "hard"
    if st.get("overflow") == "hidden" and any(num(k) is not None and num(k) <= 1 for k in ("height", "width", "max-height")):
        return "hard"
    fg, bg = _colour(st.get("color", "")), _colour(back := st.get("background-color") or st.get("background", ""))
    if fg and fg == bg and not _clear(back):  # a see-through background hides nothing
        return "hard"
    if st.get("display") == "none" or st.get("visibility") in ("hidden", "collapse"):
        return "soft"
    return None


@lru_cache(5000)
def hidden_by(style):
    """The same few styles stand on tens of thousands of cells in a company's report."""
    return hides(_css(style))


def drop_hidden(soup, page):
    marks = []
    for style in soup.find_all("style"):
        css = re.sub(r"/\*.*?\*/", "", style.string or "", flags=re.S)
        css = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
        for sel, body in RULE.findall(css)[:3000]:
            how = hides(_css(body))
            if how and ":" not in sel:
                try:
                    marks += [(e, how) for e in soup.select(sel.strip())]
                except Exception:
                    pass
    for e in soup.find_all(style=True):
        if how := hidden_by(e["style"]):
            marks.append((e, how))
    marks += [(e, "soft") for e in soup.find_all(hidden=True)]
    marks += [(e, "sr") for e in soup.find_all(class_=SR)]
    marks += [(e, "soft") for e in soup.find_all("template")]
    controlled = {x for a in soup.find_all(["a", "button", "label", "summary"]) for x in
                  f"{a.get('aria-controls', '')} {a.get('data-target', '')} {a.get('data-bs-target', '')} {a.get('href', '') if str(a.get('href', '')).startswith('#') else ''}".replace("#", " ").split()}
    for e, how in marks:
        if e.decomposed or e.name in ("html", "body", "script", "style"):
            continue
        txt = clean(e.get_text(" ", strip=True))
        if not txt:
            continue
        if is_order(txt):
            page.warn("injection", "Removed hidden text that tried to give instructions to an AI agent.")
        elif how == "sr":
            continue
        elif how == "soft" and (e.get("role") == "tabpanel" or any(
                PANEL.search(" ".join(a.get("class") or []) + " " + (a.get("id") or "")) or a.get("id") in controlled
                for a in [e, *list(e.parents)[:2]])):
            continue  # folded tabs and accordions are real content
        e.decompose()


# ---------- content ----------
BLOCK = {"p", "div", "li", "ul", "ol", "dl", "dt", "dd", "section", "article", "main", "header", "footer", "aside", "nav",
         "blockquote", "pre", "figure", "figcaption", "form", "fieldset", "address", "details", "summary", "hr", "table", "body", "tr", "td", "th"}
HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}
SKIP = {"script", "style", "noscript", "iframe", "head", "template", "select", "button", "object"}


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def tidy(grid):
    """Joins columns that only exist for layout: a value repeated across a span, a "$" on its own, an empty gap."""
    w = max(map(len, grid))
    grid = [g + [""] * (w - len(g)) for g in grid]
    out = [[g[0]] for g in grid]
    for c in range(1, w):
        joined = []
        for g, row in zip(grid, out):
            a, b = row[-1], g[c]
            if a == b or not b or a.lstrip("$€£¥( ") == b:
                joined.append(a)
            elif not a:
                joined.append(b)
            elif re.fullmatch(r"[$€£¥(\s]+", a) and re.match(r"[\d(.\-—–]", b):
                joined.append(a + b)
            elif re.fullmatch(r"[)%\s]+", b):
                joined.append(a if a.endswith(b) else a + b)
            else:
                break
        if len(joined) == len(grid):
            for row, v in zip(out, joined):
                row[-1] = v
        else:
            for g, row in zip(grid, out):
                row.append(g[c])
    return [[re.sub(r"\(\s+(?=[\d$])", "(", v) for v in row] for row in out]


def table_md(t):
    grid, spans, far, wide = [], {}, {}, 0  # far: the last column that a cell reaches in each row
    for r, tr in enumerate(x for x in t.find_all("tr") if x.find_parent("table") is t):
        row, c = [], 0
        cells = iter(tr.find_all(["td", "th"], recursive=False))
        while True:
            if (r, c) in spans:
                row.append(spans[r, c]); c += 1
                continue
            cell = next(cells, None)
            if cell is None:
                if far.get(r, -1) > c:
                    row.append(""); c += 1
                    continue
                break
            for x in cell.find_all("sup"):
                if not x.find("a") and x.previous_sibling and RAISED.fullmatch(x.get_text()):
                    x.replace_with("^" + x.get_text().strip())
                    cell.smooth()
            val = squash(cell.get_text(" ")).replace("|", "\\|")
            if not val and (img := next((x for x in cell.descendants if isinstance(x, Tag) and x.name == "img" and x.get("alt") is not None), None)):
                val = img["alt"]
            wide += str(cell.get("colspan", "")) not in ("", "1")
            n = lambda k: max(1, min(100, int(cell.get(k)) if str(cell.get(k, "")).isdigit() else 1))
            for dr in range(n("rowspan")):
                for dc in range(n("colspan")):
                    spans[r + dr, c + dc] = val
                far[r + dr] = max(far.get(r + dr, -1), c + dc)
        grid.append(row)
    grid = [g for g in grid if any(g)]
    if not grid:
        return ""
    top = next((x for x in t.find_all("tr") if x.get_text(strip=True) or x.find("img")), None)
    if top and len(grid) > 3 and any(str(c.get("colspan", "1")) not in ("", "1") for c in top.find_all(["td", "th"], recursive=False)) and len(grid[0]) == len(grid[1]) and len(set(grid[0])) > 1 \
            and any(a == b and a for a, b in zip(grid[0], grid[0][1:])) and all(not c or YEAR.match(c) or not re.match(r"[$€£(\-−]*\d", c) for c in grid[1]) and len({(a, b) for a, b in zip(grid[0], grid[1])}) == len(grid[0]):
        grid = [[a if a == b or not b else f"{a} {b}".strip() for a, b in zip(grid[0], grid[1])], *grid[2:]]
    if wide > len(grid) or any(c.strip() in ("$", ")") for g in grid for c in g):  # nearly every row spans columns, as in company filings
        grid = tidy(grid)
    w = max(map(len, grid))
    lines = ["| " + " | ".join(g + [""] * (w - len(g))) + " |" for g in grid]
    return "\n".join([lines[0], "|" + " --- |" * w, *lines[1:]])


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:24].strip("-") or "part"


class Builder:
    def __init__(self, page):
        self.page, self.path, self.buf, self.n, self.quote = page, [], [], 0, 0
        self.pending = []

    def title(self):
        return " > ".join(t for _, t in self.path[-2:]) or self.page.title or "Start of page"

    def push(self, s):
        self.buf.append(s)

    def newline(self):
        if self.buf and not self.buf[-1].endswith("\n"):
            self.buf.append("\n")

    def safe(self, text, quoted=False):
        text, removed, quotes = scrub(text, quoted)
        if removed:
            self.page.warn("injection", "Removed page text that tried to give instructions to an AI agent.")
        return text

    def add(self, kind, title, content):
        self.n += 1
        title = squash(self.safe(title))[:160] or kind.title()
        self.page.slices.append(Slice(f"{kind[0]}{self.n}-{slug(title)}", kind, title, content))

    def line_above(self):
        """The short line just before a table, which names it on pages without real headings."""
        for x in [x for x in "".join(self.buf[-60:]).replace("\x02", "").replace("\x03", "").split("\n") if x.strip()][:-6:-1]:
            x = squash(x)
            if re.fullmatch(r"(?i)table of contents|index|\d+", x):
                continue
            if x.startswith(("|", "[Table")) or len(x) > 140:
                return None
            if len(x) > 5 and not re.match(r"[(\d]|.*[.;:,]$", x) and re.search(r"[A-Za-z]{4}", x):
                return x
        return None

    def flush(self):
        raw = "".join(self.buf)
        self.buf = []
        # Quoted passages are fenced with \x02..\x03 while walking.
        parts = re.split("(\x02.*?\x03)", raw, flags=re.S)
        text = "".join(self.safe(p.strip("\x02\x03"), p.startswith("\x02")) for p in parts)
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        long = [x for x in lines if 45 <= len(x) <= 80]
        if len(lines) > 5 and len(long) >= .6 * len(lines) and sum(len(re.findall(r"[a-z]{2,}", x)) >= 5 and not re.search(r"[{};=<>|]", x) for x in long) >= .8 * len(long):
            text = "\n".join(unwrap(text))  # old plain-text documents break every line at a fixed width
        text = re.sub(r"^([A-Z][\w \-]{1,28}:)[ \t]*\n\s*(?=[^\n]{1,120}$)(?![^\n]*:$)", r"\1 ", text, flags=re.M)  # "Status:" and "Final" are one line
        paras = [q for p in text.split("\n") if (q := re.sub(r"[ \t\r\f\v]+", " ", p).strip())]
        if paras:
            chunks, cur, size = [], [], 0
            for p in paras:
                for piece in ([p] if tokens(p) <= MAX_TOKENS else re.findall(r".{1,3200}(?:\s|$)|.{1,3200}", p, re.S)):
                    if cur and size + tokens(piece) > MAX_TOKENS:
                        chunks.append(cur); cur, size = [], 0
                    cur.append(piece); size += tokens(piece)
            chunks.append(cur)
            for i, c in enumerate(chunks):
                self.add("section", self.title() + (f" (part {i + 1} of {len(chunks)})" if len(chunks) > 1 else ""), "\n".join(c))
        for item in self.pending:
            self.add(*item)
        self.pending = []

    def walk(self, node):
        for ch in list(node.children):
            if isinstance(ch, NavigableString):
                if type(ch) is NavigableString:
                    self.push(re.sub(r"\s+", " ", str(ch)) if node.name != "pre" else str(ch))
                continue
            if not isinstance(ch, Tag) or ch.name in SKIP:
                continue
            n = ch.name
            if n in HEAD:
                self.flush()
                lvl, t = int(n[1]), re.sub(r"\s*[#¶]+$", "", squash(ch.get_text(" ")))
                if t:
                    self.page.signals["headed"] = True
                    self.path = [p for p in self.path if p[0] < lvl] + [(lvl, t)]
                    if DATE.search(t):  # "22.0.0 (24 April 2024)": the date stands only in the heading, so it is part of the text
                        self.push(t + "\n")
            elif n == "dl" and len(ch.get_text()) > 250 * max(1, len(ch.find_all("dt"))):
                # Reference pages describe one setting per term, so each term is its own slice.
                self.flush()
                keep = self.path
                for d in ch.find_all(["dt", "dd"]):
                    if d.find_parent("dl") is not ch:
                        continue
                    if d.name == "dt":
                        self.flush()
                        self.path = [*keep, (7, re.sub(r"\s*[#¶]+$", "", squash(d.get_text(" ")))[:120])]
                    else:
                        self.newline(); self.walk(d); self.newline()
                self.flush()
                self.path = keep
            elif n == "table" and (not ch.find("table") or "infobox" in (ch.get("class") or [])) and len(ch.find_all("tr")) > 1 and len(ch.find_all(["td", "th"])) > 2:
                md = self.safe(table_md(ch))
                cap = ch.find("caption")
                name = squash(cap.get_text(" ")) if cap else self.line_above() if not self.path and self.line_above() else f"{self.title()} (table)"
                if md:
                    self.pending.append(("table", name, (f"{name}\n" if cap else "") + md))
                    self.newline()
                    self.push(md + "\n" if tokens(md) <= INLINE_TABLE else f"[Table: {name}, in its own slice]\n")
            elif n == "svg":
                label = squash(ch.get("aria-label") or "")
                vals = [squash(x.get_text(" ")) for x in ch.find_all(["title", "desc", "text"])]
                vals = [v for v in vals if v]
                if len(vals) > 1 or (label and vals):
                    fig = ch.find_parent("figure")
                    cap = fig and fig.find("figcaption")
                    name = label or (squash(cap.get_text(" ")) if cap else vals[0])
                    self.pending.append(("chart", name, self.safe(name + "\n" + "\n".join(vals))))
            elif n == "img":
                alt = squash(ch.get("alt") or "")
                if is_order(alt):
                    self.page.warn("injection", "Removed hidden text that tried to give instructions to an AI agent.")
                elif len(alt) > 3:
                    self.push(f" [Image: {alt}] ")
            elif n == "br":
                self.push("\n")
            elif n == "sup" and RAISED.fullmatch(t := ch.get_text()) and re.search(r"[\w)]$", "".join(self.buf[-2:])):
                self.push(f"[{t.strip()}]" if ch.find("a") else f"^{t.strip()}")
            elif n in ("blockquote", "q", "pre", "code"):
                if n in ("blockquote", "pre"):
                    self.newline()
                if self.quote or ch.find(list(HEAD) + ["table"]):
                    self.walk(ch)
                else:
                    self.quote += 1
                    self.push("\x02"); self.walk(ch); self.push("\x03")
                    self.quote -= 1
                if n in ("blockquote", "pre"):
                    self.newline()
            elif n in ("nav", "footer", "aside") and node.name != "article":
                self.flush()
                keep, self.path = self.path, [(1, {"nav": "Navigation", "footer": "Footer", "aside": "Sidebar"}[n])]
                self.walk(ch); self.flush()
                self.path = keep
            elif n in BLOCK:
                self.newline()
                if n == "li":
                    self.push("- ")
                self.walk(ch)
                self.push(" ") if n in ("td", "th") else self.newline()
            else:
                self.walk(ch)


OUTDATED = re.compile(
    r"\b(?:(?:has|have) been|was|is|are|now)\s+(?:superseded|replaced|obsoleted|retired|withdrawn|rescinded|repealed)\b(?!\s+(?:in part|the))"
    r"|^\W*(?:superseded|replaced|obsoleted) by\b"
    r"|\b(?:this|the) (?:page|document|version|article|guide|policy|notice|release)\s+(?:is|has been|was)\s+(?:now )?(?:out ?of ?date|outdated|archived|deprecated|no longer (?:current|maintained|updated|in (?:force|effect)|valid))"
    r"|\b(?:you are (?:viewing|reading)|this is) an? (?:old|older|archived|outdated|previous|superseded)\s+(?:version|copy|edition)", re.I | re.M)
WALL = re.compile(r"\b(?:sign|log) ?in (?:to|or)\b[^.\n]{0,60}\b(?:view|read|see|continue|access|register|repl)|\b(?:members|subscribers) only\b|\byou must (?:be logged|log|sign) ?in\b|\blogin required\b|\bplease (?:sign|log) ?in\b", re.I)


VISITORS = re.compile(r"(?:^|[-_ ])(?:comments?|commentlist|repl(?:y|ies)|disqus|reviews?|discussion|guestbook|user-?content)(?:$|[-_ ])", re.I)


def by_visitor(e):
    """Whether a piece of a page stands among its comments or reviews, which anyone may write."""
    return any(VISITORS.search(" ".join(x.get("class") or []) + " " + (x.get("id") or "")) or "comment" in str(x.get("itemtype", "")).lower() for x in [e, *e.parents] if x.name not in (None, "[document]", "html", "body"))


def same_site(a, b):
    """True for two addresses of one owner, as docs.x.org and www.x.org."""
    a, b = ((urlsplit(u).hostname or "").split(".") for u in (a, b))
    keep = 3 if len(a) > 2 and len(a[-1]) == 2 and len(a[-2]) <= 3 else 2
    return a[-keep:] == b[-keep:]


def words_of(text):
    return set(re.findall(r"[a-z0-9.]+", text.lower()))


def find_replacement(soup, page):
    """Only trust a banner: near the top, or a sentence about this page itself."""
    body = soup.body or soup
    for e in body.find_all(["p", "div", "aside", "section", "strong", "em", "span", "li", "td"]):
        t = squash(e.get_text(" "))
        if not 10 < len(t) < 400 or not (m := OUTDATED.search(t)):
            continue
        if (box := e.find_parent("table")) and re.search(r"\b(?:Preceded|Succeeded) by\b", box.get_text(" ")):
            continue  # a line of holders of a record or an office, which is about them and not about the page
        if by_visitor(e):
            continue
        a = next((a for a in e.find_all("a", href=True) if not a["href"].startswith("#")), None)
        cls = " ".join(e.get("class") or [])
        itself = words_of(t[:m.start()])
        if not (m.start() == 0 or itself and itself <= words_of(page.title) | {"version", "edition", "release", "standard", "the"} and itself & words_of(page.title) or re.search(r"\bthis\b[^.;:]{0,40}$|\bthis (?:page|document|version|article|guide|policy|notice|release)\b[^.;:]*$|you are", t[:m.start()] + (m.group() if re.match(r"\W*(?:this|the|you are)\b", m.group(), re.I) else ""), re.I)
                or re.search(r"banner|notice|alert|warning|status|supersed|archiv", cls, re.I)):
            continue
        page.warn("outdated", scrub("This page says: " + t)[0] or "This page says it is outdated.")
        if a:
            try:
                target = urljoin(page.url, a["href"])
                if same_site(page.url, target):  # a page may say that it is old, but not send the reader to a stranger
                    page.superseded_by = target
            except ValueError:
                pass
        return


WHO = re.compile(r"\b(?:(?:Signed|Logged)[ -]in as:?|Welcome back,?) (?!an? |the )\S{1,40}(?: \(?\S+@\S+\)?)?[ .!|]*$")


def finish(page):
    """Leaves out the line that names the signed-in account, which is about the reader, and the path of links above a title."""
    for s in page.slices:
        if s.kind == "section" and "»" in s.content:
            s.content = re.sub(r"^- [^\n»]{1,60}»\s*$\n?", "", s.content, flags=re.M)
        if s.kind == "section" and WHO.search(s.content):
            s.content = "\n".join(y for x in s.content.split("\n") if (y := WHO.sub("", x).strip() if len(x) < 120 else x))
    for s in page.slices:  # headings and captions can carry orders too
        if is_order(s.title):
            s.title = scrub(s.title)[0].strip(" >") or "Part of this page"
            page.warn("injection", "Removed page text that tried to give instructions to an AI agent.")
        if s.kind != "section" and is_order(s.content):
            s.content = scrub(s.content)[0]
            page.warn("injection", "Removed page text that tried to give instructions to an AI agent.")
    if is_order(page.title):
        page.title = scrub(page.title)[0].strip(" -|") or "Untitled page"
        page.warn("injection", "Removed page text that tried to give instructions to an AI agent.")
    page.slices = [s for s in page.slices if s.content.strip()]
    page.text = "\n".join(f"{s.title}\n{s.content}" for s in page.slices if s.kind != "table")
    return page


def parse_html(html, url):
    soup = BeautifulSoup(html, "lxml")
    start = re.search(r"<body\b", html, re.I) if isinstance(html, str) else re.search(rb"<body\b", html, re.I)
    top = html[start.start() if start else 0:][:3000]
    top = top if isinstance(top, str) else top.decode("utf-8", "replace")
    if soup.head and not soup.body:  # a page may leave out <body>, and then all of it is taken for the head
        body = soup.new_tag("body")
        for x in [x for x in soup.head.contents if x.name not in ("title", "meta", "link", "base", "script", "style", "noscript", "template")]:
            body.append(x.extract())
        soup.head.insert_after(body)
    page = Page(url)
    n_scripts = sum(1 for x in soup.find_all("script") if x.get("src") or "json" not in (x.get("type") or ""))
    needs_js = bool(re.search(r"(?:enable|requires?|need|turn on) javascript|javascript (?:is )?(?:required|disabled)", str(soup.find_all("noscript")) + top, re.I))
    password = soup.find("input", type="password") is not None
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    page.raw = re.sub(r"\s*\n\s*", "\n", " ".join(x for x in (soup.body or soup).find_all(string=True) if x.parent.name not in ("script", "style", "template")))
    drop_hidden(soup, page)
    b = Builder(page)
    h1 = soup.find("h1")
    page.title = squash(b.safe(soup.title.get_text() if soup.title else "")) or (squash(b.safe(h1.get_text(" "))) if h1 else "")
    body = soup.body or soup
    b.walk(body)
    b.flush()
    text = body.get_text(" ")
    page.date = find_date(soup, squash(text))
    find_replacement(soup, page)
    if (urlsplit(url).hostname or "").endswith("wikipedia.org") and (own := soup.find("link", rel="canonical", href=True)) and urlsplit(own["href"]).hostname == urlsplit(url).hostname:
        page.url = own["href"]  # "John_Roebling" shows the article "John_A._Roebling" without saying so in the address
    base = soup.find("base", href=True)
    root = url
    if base:
        try:
            root = urljoin(url, base["href"])
        except ValueError:
            pass
    for a in body.find_all("a", href=True):
        try:
            u = urljoin(root, a["href"].strip())
        except ValueError:  # a broken address, such as http://[
            continue
        if u.startswith(("http://", "https://")):
            page.links.append((u.split("#")[0], squash(a.get_text(" "))[:200]))
    size = len(squash(text))
    if WALL.search(text) and (password or size < 1500) or password and size < 300:
        page.warn("login_required", "Some or all of this page needs a sign-in, so its content may be missing.")
    main = sum(len(x.content) for x in page.slices if x.title not in ("Navigation", "Footer", "Sidebar"))
    if any(w["code"] == "login_required" for w in page.warnings) and WALL.search(text) and main < 200:
        page.slices, main = [], 0  # "0 replies shown" on a locked page is not true, so nothing on it is offered as content
    shell = n_scripts > 0 and (main < 60 or needs_js and main < 600)
    if shell:
        page.warn("partial", "This page is built by scripts in a browser, so its content could not be read.")
    low = text.lower()
    page.signals = {
        "headed": page.signals.get("headed", False),
        "thin": shell or n_scripts > 0 and (main < 300 or unfilled(page)),  # worth a look in a real browser
        "size": main,
        "affiliate": len(re.findall(r"affiliate links?|affiliate disclosure|sponsored (?:post|content|by)|we (?:may )?earn (?:a |an )?(?:small )?(?:affiliate )?commission|promo code|coupon code", low)),
        "tested": len(re.findall(r"\b(?:we|i) (?:measured|tested|benchmarked|ran|timed|compared)\b|\bmethodology\b|\bp9[59]\b|\braw (?:data|results)\b", low)),
        "user": len(re.findall(r"\b(?:reviewed by|verified purchase|user review|posted by(?! [\w .\-]{2,40} on \d))\b", low)),
        "author": bool(soup.find(attrs={"rel": "author"}) or soup.find("meta", attrs={"name": "author"})),
    }
    return finish(page)


def unfilled(page):
    """True when most tables list names whose values are blank: a script writes them in later."""
    full = blank = 0
    for s in page.slices:
        if s.kind == "table":
            rows = [[c.strip() for c in x.strip().strip("|").split("|")] for x in s.content.split("\n")]
            for r in rows[2:]:
                if 1 < len(r) < 5 and re.search(r"\w", r[0]):
                    if any(re.search(r"\w", c) for c in r[1:]):
                        full += 1
                    else:
                        blank += 1
    return blank >= 8 and blank > full


def md_table(lines):
    """A Markdown table as tidy rows, or nothing when these lines are not one."""
    rows = [[re.sub(r"\\([~$*_|<>#-])", lambda m: m[0] if m[1] == "|" else m[1], c.strip()) for c in re.split(r"(?<!\\)\|", x.strip().strip("|"))] for x in lines]
    if len(rows) < 3 or not all(re.fullmatch(r":?-+:?", c) for c in rows[1]):
        return ""
    n = len(rows[0])
    rows = [(x + [""] * n)[:max(n, len(x))] for x in rows]
    return "\n".join("| " + " | ".join(x) + " |" for x in [rows[0], ["---"] * n, *rows[2:]])


INLINE = r"a|abbr|b|br|code|div|em|i|img|kbd|p|small|span|strong|sub|sup|u"


def tidy_markdown(text, page):
    """Markdown may hold HTML tables, tags and link addresses. Tables become rows, and of the rest only the words are kept."""
    def table(m):
        t = BeautifulSoup(m[0], "lxml").find("table")
        md = table_md(t) if t and not t.find("table") else ""
        return "\n\n" + (md if md.count("\n") > 1 else t.get_text(" ") if t else "") + "\n\n"

    def link(m):
        if m[2].startswith(("http://", "https://")):
            page.links.append((m[2].split()[0].split("#")[0], squash(m[1])[:200]))
        return m[1]
    parts = re.split(r"(^```.*?^```[^\n]*$|`[^`\n]+`)", text, flags=re.S | re.M)
    for n in range(0, len(parts), 2):  # what stands between the pieces of code
        x = re.sub(r"<table\b.*?</table>", table, parts[n], flags=re.S | re.I)
        x = re.sub(r"(?<!!)\[([^\[\]\n]+)\]\(([^\s()]+(?: \"[^\"\n]*\")?)\)", link, x)
        parts[n] = re.sub(rf"</?(?:{INLINE})(?:\s[^<>]*)?/?>", "", x, flags=re.I)
    return "".join(parts)


def parse_text(text, url, title=""):
    first = re.search(r"\A(?:---\n.*?\n---\n)?\s*# +(\S[^\n]{2,150})", text, re.S)  # a Markdown page says its title in its first heading
    page = Page(url, title=title or (squash(re.sub(r"<[^>]*>", "", first[1])) if first else "") or url.rsplit("/", 1)[-1], raw=text)
    if first:
        text = tidy_markdown(text, page)
    b = Builder(page)
    lines, fence = text.split("\n"), False
    skip = 0
    for i, line in enumerate(lines):
        if i < skip:
            continue
        if line.startswith("```"):
            fence = not fence
        if not fence and line.lstrip().startswith("|"):
            skip = next((j for j in range(i, len(lines)) if not lines[j].lstrip().startswith("|")), len(lines))
            if md := b.safe(md_table(lines[i:skip])):
                name = f"{b.title()} (table)"
                b.pending.append(("table", name, md))
                b.push(md + "\n" if tokens(md) <= INLINE_TABLE else f"[Table: {name}, in its own slice]\n")
                continue
            skip = 0
        m = None if fence else re.match(r"(#{1,6})\s+(.+)", line)
        if m:
            b.flush()
            b.path = [p for p in b.path if p[0] < len(m[1])] + [(len(m[1]), m[2].strip())]
        else:
            b.push(line + "\n")
    b.flush()
    page.date = find_date(BeautifulSoup("", "lxml"), squash(text[:20000]))
    return finish(page)


# ---------- sentences ----------
ABBR = re.compile(r"(?:^|[\s(\[\"“])(?:[A-Za-z]|v|vs|no|nos|fig|figs|eq|sec|art|ch|pp?|vol|ed|al|inc|ltd|co|corp|jr|sr|st|dr|mr|mrs|ms|prof|cir|ct|supp|e\.g|i\.e|etc|approx|dept|est|"
                  r"jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|(?:table|figure|section|chapter|step|rule) \d+|(?:[A-Za-z]\.)+[A-Za-z])\.$", re.I)
STOPS = re.compile(r"[.!?][\"”’)\]]*(?:\[\d+\])*\s+(?=[\"“‘(\[]*[A-Z0-9])")


def sentences(line):
    out, start = [], 0
    for m in STOPS.finditer(line):
        if line[m.start()] == "." and ABBR.search(line[max(0, m.start() - 14):m.start() + 1]):
            continue
        out.append(line[start:m.end()].strip())
        start = m.end()
    return [x for x in [*out, line[start:].strip()] if x]


# ---------- PDFs ----------
HEADING = re.compile(r"(?:(?:\d+|[A-Z])(?:\.\d+)*\.?\s+[A-Z][^.!?|]{2,70}|(?:Section|Article|Chapter|Part|Appendix)\s+[\dA-Z][^!?|]{0,70}|Abstract|References|Introduction|Conclusions?)$")
CAPTION = re.compile(r"\s*(?:Table|TABLE|Exhibit|Schedule)\s+[\dA-Z][\w.\-]*\s*[.:]")
YEAR = re.compile(r"(?:1[5-9]|20)\d\d$")


def powers(s):
    """PDF text flattens 10 to the power 19 into 1019, which reads as another number."""
    return re.sub(r"(\d\.\d+\s*[·×]\s*10)(\d{1,2})\b", r"\1^\2", s)


def unwrap(text):
    """Joins the short lines of a printed column back into paragraphs."""
    out, prev = [], ""
    for line in (x.strip() for x in text.split("\n")):
        if not line:
            prev = ""
            continue
        prose = len(prev) >= 35 and len(re.findall(r"\d", prev)) < len(prev) / 4 and not HEADING.match(prev)
        if out and prose and not HEADING.match(line) and not CAPTION.match(line) and not re.match(r"[•▪●\-–*]\s", line):
            joined = out[-1][:-1] + line if re.search(r"[a-z]-$", prev) and line[0].islower() else out[-1] + " " + line
            out[-1] = joined
        else:
            out.append(line)
        prev = line
    return out


def gutter(lines):
    """Finds the blank strip between two printed columns, if there is one."""
    wide = [x for x in lines if len(x.rstrip()) > 40]
    if len(wide) < 4:
        return None
    width = max(len(x.rstrip()) for x in wide)
    best = None
    for c in range(width * 3 // 10, width * 7 // 10):
        clear = [x for x in wide if not x[c:c + 3].strip()]
        both = [x for x in clear if x[:c].strip() and re.search(r"[a-z]{3,}\W+[a-z]{2,}\W+[a-z]{2,}", x[c:]) and re.match(r"\s{0,2}\S", x[c + 3:] or "x")]
        score = len(clear) + 2 * len(both)
        if len(clear) >= .85 * len(wide) and len(both) >= max(3, .4 * len(wide)) and (not best or score > best[0]):
            best = (score, c)
    return best and best[1] + 1


def cells(line):
    return [(m.start(), m.end(), m.group().strip()) for m in re.finditer(r"\S+(?: {1,2}\S+)*", line)]


VALUE = re.compile(r"[<>~≈±$€£]*\s*[-+−]?\d[\d,.]*\s*(?:%|[a-zA-Z†‡*]{0,3})$|[-–—]$|[-+−]?\d[\d,.]*\s*[·×±(]")


def headings(rows, n, mid):
    """Names for n columns from the heading lines above the data, or blanks when unsure."""
    blank = [""] * n
    if not rows:
        return blank
    *above, last = [[c for c in r] for r in rows if len(r) > 1][-2:] or [[]]
    names = [c[2] for c in last]
    if len(last) == n:
        out = names
    elif len(last) == n - 1 and (last[0][0] + last[0][1]) / 2 > mid[1] - 12:
        out = ["", *names]
    elif len(last) > n:
        return blank
    else:
        out, prev = list(blank), -1
        for j, (a, b, v) in enumerate(last):
            c = 0 if j == 0 and a < mid[1] - 8 else min(range(prev + 1, n - (len(last) - j) + 1), key=lambda c: abs(mid[c] - (a + b) / 2))
            out[c], prev = v, c
    if above and above[0]:
        top = above[0]
        if not out[0] and (top[0][0] + top[0][1]) / 2 < mid[1] - 8:
            out[0], top = top[0][2], top[1:]
        k, rest = len(top), out[1:]
        # "Dev, Test" over "EM, F1, EM, F1": each upper name covers one full repeat of the lower ones.
        if k > 1 and len(rest) % k == 0 and rest == rest[:len(rest) // k] * k:
            out = [out[0]] + [f"{top[i // (len(rest) // k)][2]} {x}" for i, x in enumerate(rest)]
    return out


def pdf_tables(layout):
    lines = [x.rstrip() for x in layout.split("\n") if x.strip()]
    g = gutter(lines)
    regions = [[x[:g].rstrip() for x in lines], [x[g:] for x in lines]] if g else [lines]
    for region in regions:
        region = [x for x in region if x.strip()]
        rows, run = [cells(x) for x in region], []
        for i in range(len(rows) + 1):
            r = rows[i] if i < len(rows) else []
            if len(r) >= 2 and all(len(c[2]) < 60 for c in r) and not CAPTION.match(region[i]):
                run.append(i)
                continue
            if run and len(r) == 1 and (len(r[0][2]) < 40 or len(r[0][2]) < 60 and r[0][0] >= 6) and i + 1 < len(rows) and len(rows[i + 1]) >= 2 and not CAPTION.match(region[i]):
                run.append(i)  # a group label in the middle of a table
                continue
            captioned = run and any(0 <= k < len(region) and CAPTION.match(region[k]) for k in (run[0] - 1, i))
            values = lambda k: sum(bool(VALUE.match(c[2])) for c in rows[k][1:])
            years = lambda k: len(rows[k]) > 1 and all(YEAR.match(c[2]) for c in rows[k][1:])
            first = next((k for k in run if values(k) and not (k == run[0] and years(k))), None)
            data = [k for k in run if first is not None and k >= first]
            if len(run) >= (2 if captioned else 3) and data and sum(bool(values(k)) for k in data) >= .6 * len(data):
                n = max(len(rows[k]) for k in data)
                full = [rows[k] for k in data if len(rows[k]) == n]
                mid = [sum((r[c][0] + r[c][1]) / 2 for r in full) / len(full) for c in range(n)]
                grid = [headings([rows[k] for k in run if k < first], n, mid)]
                for k in data:
                    row, last = [""] * n, -1
                    for j, (a, b, v) in enumerate(rows[k]):
                        lo, hi = last + 1, n - (len(rows[k]) - j) + 1
                        c = 0 if j == 0 and a < mid[1] - 8 else min(range(lo, hi), key=lambda c: abs(mid[c] - (a + b) / 2))
                        row[c], last = v, c
                    grid.append(row)
                # A wide gap inside a label is not a column: fold mostly blank, unnamed columns to the left.
                for c in range(n - 1, 0, -1):
                    if any(grid[0]) and not grid[0][c] and sum(bool(g[c]) for g in grid) <= .4 * len(grid):
                        for g in grid:
                            g[c - 1] = squash(f"{g[c - 1]} {g[c]}")
                            del g[c]
                        n -= 1
                near = [region[k] for k in (run[0] - 1, i, run[0] - 2, i + 1) if 0 <= k < len(region) and CAPTION.match(region[k])]
                md = ["| " + " | ".join(x.replace("|", "\\|") for x in g) + " |" for g in grid]
                if not any(grid[0]):
                    md[0] = "|" + "  |" * n
                yield squash(near[0]) if near else "", "\n".join([md[0], "|" + " --- |" * n, *md[1:]])
            run = []


def pdf_page(pages, url, title):
    page = Page(url, title=title)
    b = Builder(page)
    for i, (plain, layout) in enumerate(pages, 1):
        first = next((squash(x) for x in plain.split("\n") if len(x.strip()) > 3), "")
        b.path = [(1, f"Page {i}: {first[:80]}" if not HEADING.match(first) else f"Page {i}")]
        for line in unwrap(powers(clean(plain))):
            if HEADING.match(line):
                b.flush()
                b.path = [(1, f"Page {i}"), (2, line)]
            else:
                b.push(line + "\n")
        for cap, md in pdf_tables(powers(clean(layout))):
            b.pending.append(("table", f"Page {i} > {cap or 'table'}", b.safe((cap + "\n" if cap else "") + md)))
        b.flush()
    page.raw = "\n".join(p for p, _ in pages)
    return page


def read_pages(data, first, last):
    """Plain text keeps reading order; layout text keeps table columns. Runs in a helper process."""
    from pypdf import PdfReader
    logging.disable(logging.CRITICAL)
    pages = PdfReader(io.BytesIO(data)).pages
    out = []
    for i in range(first, last):
        got = ["", ""]
        try:
            got[0] = pages[i].extract_text()
            # Layout reading is slow, so use it only where rows of numbers suggest a table.
            if sum(len(re.findall(r"(?<!\S)[$€£]?-?\d[\d,.]*%?(?!\S)", x)) >= 2 for x in got[0].split("\n")) >= (1 if re.search(r"(?m)^\s*(?:Table|TABLE)\s+\d", got[0]) else 2):
                got[1] = pages[i].extract_text(extraction_mode="layout")
        except Exception:
            pass
        out.append(tuple(got))
    return out


PART = 16  # pages of a PDF read in one go


def look_at_pdf(data):
    """(number of pages, title, day it was changed or None)"""
    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    r = PdfReader(io.BytesIO(data))
    n, about = len(r.pages), r.metadata or {}
    m = re.search(r"D:(\d{4})(\d\d)(\d\d)", str(about.get("/ModDate") or ""))
    return n, squash(clean(str(about.get("/Title") or ""))), parse_date("-".join(m.groups())) if m else None


def build_pdf(pages, url, title, changed):
    page = pdf_page(pages, url, title or url.rsplit("/", 1)[-1])
    missed = sum(not p.strip() for p, _ in pages)
    if len(squash(page.raw)) < 20:
        page.warn("partial", "This PDF has no readable text. It may be a scan.")
    elif missed > max(3, len(pages) * .1):
        page.warn("partial", f"{missed} of {len(pages)} pages could not be read in time or hold no text.")
    page.date = find_date(BeautifulSoup("", "lxml"), squash(page.raw)[:20000]) or changed
    return finish(page)


async def parse_pdf(run, data, url, seconds=11):
    """`run(work, *args)` does each piece of the reading in a helper process, because reading a PDF keeps Python busy for seconds.
    What was not read in time is left out, and the page says so."""
    n, title, changed = await run(look_at_pdf, data)
    turn = asyncio.Semaphore(4)  # so that a very long document leaves room for a short one

    async def part(a):
        async with turn:
            return await run(read_pages, data, a, min(n, a + PART))
    jobs = [asyncio.ensure_future(part(a)) for a in range(0, n, PART)]
    try:
        if jobs:
            await asyncio.wait(jobs, timeout=seconds)
        done = [j.result() if j.done() and not j.exception() else None for j in jobs]
    finally:
        for j in jobs:
            j.cancel()
            j.add_done_callback(lambda t: t.cancelled() or t.exception())
    pages = [p for k, got in enumerate(done) for p in (got or [("", "")] * (min(n, (k + 1) * PART) - k * PART))]
    return await run(build_pdf, pages, url, title, changed)
