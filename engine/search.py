"""find: gathers candidate pages, reads them, then ranks them on what they say."""
import asyncio
import datetime as dt
import json
import logging
import os
import re
import shutil
import time
from collections import Counter, OrderedDict
from itertools import zip_longest
from urllib.parse import parse_qsl, quote, urlencode, unquote, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from .facts import VERSION, asked_kinds, asks_about_someone, key_lines, person, release_rows, someone, which_thing
from .library import OWNER, same_version, looked_up, MONTH_NAMES, as_of, encyclopedia, filings, official, own_sites, phrases, polite, releases, written
from .needs import ASK, NEEDS, aside, digest, kind_of, kind_of_page, links_to, names_product
from .page import parse_date, squash
from .prizes import laureates
from .rank import asks_column, ASKING, ASKS_TABLE, RANKED_LIST, best_sentence, bm25, missing_names, outline, repeats, subject_of, role_topic, role_words, trust, units, words
from .safety import scrub
from .works import issued, referenced, titled

log = logging.getLogger("engine")
READ_SECONDS = 9
SEARCH_SECONDS = 7  # for a site's own search
CANDIDATES = 14
RESULTS, SITE_RESULTS = 4, 8  # from one site the pages are alike, so more of them are shown


# ---------- general web search. Each provider returns [{url, title, snippet}] ----------
async def tavily(client, query, days):
    """Uses TAVILY_API_KEY, else the signed-in `tvly` program, else Tavily's low no-key allowance."""
    key = os.environ.get("TAVILY_API_KEY")
    query, site = one_site(query)
    if not key and (tvly := shutil.which("tvly")):
        for wait in (.6, 0):  # one retry: a brief refusal is common when several searches run at once
            try:
                return await signed_in(tvly, query, days, site)
            except Exception as e:
                log.warning("tvly search failed: %s %s", type(e).__name__, e if isinstance(e, RuntimeError) else "")
                if isinstance(e, asyncio.TimeoutError):
                    break
                await asyncio.sleep(wait)
    head = {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}
    body = {"query": query[:390], "max_results": 10}
    if site:
        body["include_domains"] = [site]
    if days:
        body["start_date"] = str(dt.date.today() - dt.timedelta(days=days))
    r = await client.post("https://api.tavily.com/search", json=body, headers=head, timeout=7)
    r.raise_for_status()
    return tavily_hits(r.json())


def tavily_hits(data):
    return [{"url": x["url"], "title": x.get("title") or "", "snippet": x.get("content") or ""} for x in data.get("results", [])]


def one_site(query):
    """Our own "site:x.org" at the end of a search, taken apart: (words, site)"""
    m = re.search(r" site:([a-z0-9.\-]+\.[a-z]+)$", query)
    return (query[:m.start()], m[1]) if m else (query, None)


def reason(text):
    """The end of an error message, short and without anything that looks like a key."""
    return re.sub(r"\S*(?:tvly-|eyJ)\S*|\b[A-Za-z0-9_\-]{24,}\b", "***", " ".join(text.decode("utf-8", "replace").split()))[-160:]


async def signed_in(tvly, query, days, site=None):
    # The question goes in through stdin ("-"), so it can never be read as an option.
    args = ["search", "--json", "--max-results", "10"]
    if days:
        args += ["--start-date", str(dt.date.today() - dt.timedelta(days=days))]
    if site:
        args += ["--include-domains", site]
    p = await asyncio.create_subprocess_exec(tvly, *args, "-", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate((" ".join(query.split())[:390] + "\n").encode()), 6)
    finally:
        if p.returncode is None:
            p.kill()
            await p.wait()
    if p.returncode:
        raise RuntimeError(f"exit {p.returncode}: {reason(err or out)}")
    return tavily_hits(json.loads(out))


async def wikipedia(client, query, days):
    r = await polite(client, "https://en.wikipedia.org/w/api.php", timeout=6, params={
        "action": "query", "list": "search", "srsearch": query[:290], "format": "json", "srlimit": 8})
    return [{"url": "https://en.wikipedia.org/wiki/" + x["title"].replace(" ", "_"), "title": x["title"],
             "snippet": BeautifulSoup(x.get("snippet", ""), "lxml").get_text()} for x in r.json()["query"]["search"]]


PROVIDERS = [tavily, wikipedia]  # tried in order until one answers
PROVIDER_SECONDS = 6.5  # for each, retries included
GATHER_SECONDS = 10  # for all searches and archives together, so that there is always time left to read


def quiet(*_):
    """Used when nobody is listening to the progress of a search."""


async def web_search(client, query, days, tell=quiet):
    for p in PROVIDERS:
        try:
            if hits := await asyncio.wait_for(p(client, query, days), PROVIDER_SECONDS):
                tell("found", len(hits), p.__name__)
                return hits
        except Exception as e:
            limit = isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (429, 432, 433)
            tell("refused", getattr(p, "__name__", "?"), "limit" if limit else "failed")
            log.warning("search provider %s failed: %s", getattr(p, "__name__", "?"), type(e).__name__)
    return []


# ---------- a site's own search ----------
def fill(search_url, q):
    if re.search(r"\{\w+\}|%7B\w+%7D", search_url):
        return re.sub(r"\{\w+\}|%7B\w+%7D", quote(q), search_url)
    u = urlsplit(search_url)
    pairs = parse_qsl(u.query, keep_blank_values=True)
    name = next((k for k, v in pairs if not v), None) or next((k for k, _ in pairs if k in ("q", "query", "s", "search", "term")), "q")
    pairs = [(k, v) for k, v in pairs if k != name] + [(name, q)]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(pairs), ""))


def read_hits(body, ctype, url):
    if "json" in ctype or body[:1] in (b"{", b"["):
        try:
            data = json.loads(body)
        except ValueError:
            return []
        out = []

        def visit(n):
            if isinstance(n, dict):
                link = next((n[k] for k in ("url", "link", "href", "path", "permalink") if isinstance(n.get(k), str)), None)
                if link:
                    text = lambda *ks: next((n[k] for k in ks if isinstance(n.get(k), str)), "")
                    out.append({"url": urljoin(url, link), "title": text("title", "name", "heading"),
                                "snippet": text("snippet", "description", "summary", "excerpt", "content", "text"),
                                "date": parse_date(text("date", "updated", "modified", "published", "published_date"))})
                else:
                    for v in n.values():
                        visit(v)
            elif isinstance(n, list):
                for v in n:
                    visit(v)
        visit(data)
        return out
    soup = BeautifulSoup(body, "lxml")
    for t in soup(["nav", "footer", "header", "script", "style"]):
        t.decompose()
    out = []
    for a in soup.find_all("a", href=True):
        u = urljoin(url, a["href"])
        if u.startswith("http") and not a["href"].startswith("#") and urlsplit(u).path != urlsplit(url).path:
            box = a.find_parent(["li", "article", "tr", "p", "div"])
            out.append({"url": u.split("#")[0], "title": squash(a.get_text(" ")), "snippet": squash(box.get_text(" "))[:500] if box else ""})
    return out


async def site_search(fetcher, search_url, query, account):
    until = asyncio.get_running_loop().time() + SEARCH_SECONDS

    async def one(q):
        try:
            url, status, ctype, body, _ = await fetcher.raw(fill(search_url, q), account, until=until)
            return read_hits(body, ctype, url) if status < 400 else []
        except Exception as e:
            log.warning("site search failed: %s", type(e).__name__)
            return []
    hits = await one(query)
    if len(hits) < 4:  # many site searches need every word to match, so try fewer
        keys = sorted(dict.fromkeys(w for w in re.findall(r"[\w'\-]+", query) if len(w) > 3 and words(w)), key=len, reverse=True)[:5]
        for more in await asyncio.gather(*(one(k) for k in keys)):
            hits += more
    if len(hits) < 3:
        u = urlsplit(search_url)
        try:
            async with asyncio.timeout_at(until):
                home = await fetcher.page(f"{u.scheme}://{u.netloc}/", account)
            hits += [{"url": l, "title": t, "snippet": ""} for l, t in home.links if urlsplit(l).netloc == u.netloc and urlsplit(l).path != u.path]
        except Exception:
            pass
    return hits


# ---------- ranking ----------
def canon(url):
    u = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(u.query) if not k.startswith("utm_") and k not in ("ref", "gclid", "fbclid")]
    path = re.sub(r"^/en[-_][a-z]{2}(?=/)", "/en", u.path, flags=re.I)  # the same page for another region
    return (u.hostname or "").removeprefix("www."), u.port, path.rstrip("/") or "/", urlencode(sorted(q))


def one_page(url):
    """The same for every format and region a page comes in: /limits/, /limits/index.md, /en_eu/limits.html and /limits/limits.xml"""
    host, port, path, q = canon(url)
    path = re.sub(r"^/en(?:[-_][a-z]{2})?(?=/.)", "", path, flags=re.I)
    path = re.sub(r"(?:/index)?\.(?:md|x?html?|txt|xml|csv)$|/index$", "", path)
    return host, port, re.sub(r"/([^/]{4,})/\1$", r"/\1", path), q


def clean(url):
    """An address without the parts that only tell where a visitor came from."""
    u = urlsplit(url)
    if not u.query and not u.port:
        return url
    return urlunsplit((u.scheme, u.netloc.removesuffix(":443" if u.scheme == "https" else ":80"), u.path, "&".join(x for x in u.query.split("&") if not re.match(r"(?:utm_\w+|ref|reqsrc|gclid|fbclid)=", x)), ""))


def dedupe(hits):
    seen, out = set(), []
    for h in hits:
        if h["url"].startswith(("http://", "https://")) and "@" not in urlsplit(h["url"]).netloc and (k := canon(h["url"])) not in seen:
            seen.add(k); out.append(h)
    raw = lambda h: bool(re.search(r"\.(?:xml|csv|txt)$", urlsplit(h["url"]).path, re.I))
    readable = {one_page(h["url"])[::2] for h in out if not raw(h)}
    return [h for h in out if not raw(h) or one_page(h["url"])[::2] not in readable]  # the same list as bare data


MAKER_ENDS = r"(?:-?lang|project|js|db|sql|soft|hq|labs|foundation|software)?"
NEWEST = re.compile(r"\b(?:newest|latest|most recent|first (?:released|ship\w*|stable)|release dates?|initial releases?|LTS)\b", re.I)


def maker(url, query):
    """True when the site carries a name from the question, like github.com for GitHub Actions or rust-lang.org for Rust."""
    labels = (urlsplit(url).hostname or "").removeprefix("www.").split(".")
    if len(labels) < 2:
        return False
    if labels[-2] in set(re.findall(r"[a-z0-9\-]{3,}", query.lower() if not re.search(r"\s[A-Z]", query) else " ".join(re.findall(r"\b[A-Z][\w\-]*", query)).lower())):
        return True
    names = {n.lower() for n in re.findall(r"\b[A-Z][A-Za-z0-9]+\b", query)}
    return any(re.fullmatch(re.escape(n) + MAKER_ENDS, labels[-2]) for n in names)


RESEARCH = re.compile(r"\b(?:papers?|et al|preprint|arxiv|BLEU|top-[15]|ImageNet|mAP(?:-?\d+)?|perplexity|F1|ablation|state[- ]of[- ]the[- ]art)\b")
ARXIV_ID = re.compile(r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv:\s?|/(?:abs|papers?|pdf)/)(\d{4}\.\d{4,5})(?!\d)", re.I)


def page_of_row(page, line):
    """The page of the release itself, when the row of a list of releases links to one."""
    s, i = line
    v = VERSION.search(units(s)[1][i])
    if not v:
        return None
    host = urlsplit(page.url).hostname
    for u, text in page.links:
        at = urlsplit(u)
        if at.hostname == host and at.path != urlsplit(page.url).path and not re.search(r"\.(?:zip|t?gz|xz|bz2|exe|msi|pkg|dmg|asc|sig|patch|diff)$", at.path) and any(same_version(x, v[1]) for x in re.findall(r"(?<![\d.])\d+(?:\.\d+)+(?![\d])", re.sub(r"(?<=\d)[_-](?=\d)", ".", at.path.rsplit("/", 1)[-1] or at.path.rstrip("/").rsplit("/", 1)[-1]) + " " + text)):
            return u
    return None


def cited_paper(hits):
    """The paper that several of the pages found are about, by the arXiv number they give: a question seldom quotes the exact title."""
    votes = {}
    for n, h in enumerate(hits):
        if p := h.get("page"):
            own = set(ARXIV_ID.findall(h["url"]))
            ids = own or set(ARXIV_ID.findall(" ".join(u for u, _ in p.links) + " " + p.text[:100_000]))
            for i in ids:  # a page with one number is about that paper, one with fifty is a list of references
                votes.setdefault(i, []).append(2 if own else 1 / len(ids) ** .5)
    best = max(votes, key=lambda i: sum(votes[i]), default=None)
    return f"https://arxiv.org/pdf/{best}" if best and (len(votes[best]) > 1 or sum(votes[best]) >= 1) else None


def concerns(h, query):
    """Whether the address or the title of a page names the product: "Google Pub/Sub" is on /pubsub/quotas, and not on /dataflow/quotas."""
    name = [w for w in re.findall(r"[^\W_]+", subject_of(query)) if w[0].isupper() or w[0].isdigit()][1:]  # without the maker
    path, title = urlsplit(h["url"]).path.lower(), h["name"].lower()
    if not name:
        return True
    if "".join(name).lower() in re.sub(r"[\W_]", "", path + " " + title):
        return True
    said = set(words(re.sub(r"[-_/.]", " ", path) + " " + title))
    return bool(set(words(" ".join(name))) & said) and "/" not in subject_of(query)


LANGUAGES = set("aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv "
                "ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my "
                "na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty "
                "ug uk ur uz ve vi vo wa wo xh yi yo za zh zu".split())  # ISO 639-1, without English
TRANSLATED = set("ar bg bn cs da de el es et fa fi fr he hi hr hu ja ko lt lv nb nl pl pt ro ru sk sl sv th tr ur vi zh".split())  # seldom the name of a folder for anything else
COUNTRIES = {"cn", "jp", "mx"}  # sites that name a translation after the country


def foreign(url):
    """True for a page in another language than English, by its address: /es/, /docs/pt-br/, /zh_cn/.
    A developer guide in /latest/dg/ or a user guide in /ug/ is not: a code that is also a common folder name only counts as the first folder."""
    u = urlsplit(url)
    for n, folder in enumerate(x.lower() for x in u.path.split("/") if x):
        code, _, region = folder.replace("_", "-").partition("-")
        if len(code) == 2 and (code in LANGUAGES and re.fullmatch(r"[a-z]{2}|[a-z]{4}|419", region) or not region and (code in TRANSLATED or n == 0 and (code in LANGUAGES - {"ai", "io", "ml", "ug", "sg", "my", "os", "is", "to", "no", "so", "or", "as", "uk", "ca"} or code in COUNTRIES))):
            return True
    return bool(re.search(r"(?:^|&)(?:hl|lang|locale)=(?!en)[a-z]{2}", u.query, re.I))


def in_english(url):
    """Where the English version of a translated page usually is: /en/news/ for /zh_cn/news/. None when its address names no language."""
    u = urlsplit(url)
    folders = u.path.split("/")
    for n, x in enumerate(folders):
        if x and foreign(f"https://a.test/{x}/"):
            return urlunsplit((u.scheme, u.netloc, "/".join(folders[:n] + ["en"] + folders[n + 1:]), u.query, ""))
        if x and n > 2:
            break
    return None


async def announcements(client, query):
    """The maker's own page for each release asked about, best first."""
    name, site, wanted = await releases(client, query)
    if not name:
        return []
    ours = lambda u: maker(u, name) or bool(OWNER.get(name)) and maker(u, OWNER[name]) or bool(site) and ("." + (urlsplit(u).hostname or "")).endswith("." + site)
    early = re.compile(r"\d(?:rc|a|b)\d|release candidate|\b(?:alpha|beta|preview)\b|-(?:rc|beta|alpha)", re.I)
    only = f" site:{site}" if site else ""

    async def one(cycle, day):
        date = f"{MONTH_NAMES[int(day[5:7]) - 1]} {int(day[8:])}, {day[:4]}"
        ask = f"{name} {cycle} released {date} official announcement"  # the whole web too, since a maker may announce on another site
        lists = await asyncio.gather(*(web_search(client, ask + x, None) for x in dict.fromkeys(("", only))))
        got = [h for group in zip_longest(*lists) for h in group if h]
        # The source text of a page, "x-released.md", often lacks the date that the page itself shows.
        # Search may know only a translation of the announcement. Its English version is tried in its place, and dropped again if there is none.
        got = [h | {"url": en, "title": f"{name} {cycle}", "snippet": ""} if ours(h["url"]) and foreign(h["url"]) and (en := in_english(h["url"])) else h for h in got]
        got = dedupe([y for h in got for y in ([h | {"url": h["url"][:-3]}, h] if h["url"].endswith(".md") and "github" not in h["url"] else [h])])
        number = re.compile(rf"(?<!\d){re.escape(cycle).replace(chr(92) + '.', '[._-]?')}(?!\d)")
        return [h | {"release": (cycle, day)} for h in got if ours(h["url"]) and not foreign(h["url"]) and not early.search(h["url"] + " " + h["title"])
                and number.search(urlsplit(h["url"]).path + " " + h["title"])][:5]
    if not wanted:  # the calendar is too coarse, so the maker's list of all releases has to do
        return [h | {"history": True} for h in await web_search(client, f"{name} release history all versions with dates{only}", None) if ours(h["url"]) and not foreign(h["url"])][:4]
    lists = await asyncio.gather(*(one(*r) for r in wanted), return_exceptions=True)
    return [h for l in lists if isinstance(l, list) for h in l]


FIRST_HAND = re.compile(r"\b(?:prizes?|awards?|awarded|laureates?|official|first-party|history|pricing|price|limits?|quotas?|security|registry|registries|guidelines?|regulations?)\b", re.I)


BRANDS = {"azure": "microsoft.com", "gcp": "google.com", "firebase": "google.com", "aws": "amazon.com"}  # a product family whose maker has another name


def makers(name, hits):
    """The site of whoever makes a product, seen from which sites come up for it: supabase.com for Supabase."""
    named, seen = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]+", name)}, Counter()
    for h in hits:
        labels = (urlsplit(h["url"]).hostname or "").removeprefix("www.").split(".")
        if len(labels) > 1 and labels[-1] in ("com", "io", "dev", "org", "net", "ai", "app", "co", "sh"):
            site = ".".join(labels[-2:])
            seen[site] += 3 * (labels[-2] in named or any(BRANDS.get(n) == site for n in named)) + bool(named & set(labels[:-2]))
    return [s for s, n in seen.most_common(1) if n > 1]


async def first_hand(fetcher, query, topic, days, more=""):
    """Pages by the organisation or place the question names, since it knows its own dates, prizes and prices best."""
    client = fetcher.client
    if rule := not topic and issued(query):
        number, site = rule
        near = re.compile(rf"(?<!\d){re.escape(number)}(?!\d)", re.I)
        return [h | {"own": site} | ({"original": True} if near.search(h["url"] + " " + h["title"]) else {}) for h in await web_search(client, f"{query} site:{site}", days) if ("." + (urlsplit(h["url"]).hostname or "")).endswith("." + site)][:4]
    if not topic and not asked_kinds(query) and not FIRST_HAND.search(query):
        return []
    name = topic and max(phrases(query), key=len, default="")  # "AWS Lambda pricing price cost", without the rest of the question
    articles = [] if topic else [asyncio.ensure_future(fetcher.page(h["url"])) for h in encyclopedia(query)[:2] if h["reference"] >= .5]
    sites, docs = await gather(PROVIDER_SECONDS, asyncio.wait_for(own_sites(client, query, tries=3 if topic else 1), 4 if topic else 2.5), web_search(client, f"{name} {topic} official documentation", days) if name else asyncio.sleep(0, []))
    docs = docs or []
    if not sites and not topic:  # that lookup refuses a caller who asks often, but the article on the thing links to the same site and is read anyway
        found = await gather(3, *articles)
        sites = list(dict.fromkeys(s for p in found if p and (s := official(p))))
    for a in articles:
        a.cancel() if not a.done() else a.exception()
    sites = sites or makers(name, docs) if name else sites or []
    asks = [(q, s) for s in sites for q in dict.fromkeys(x for x in ((f"{name} {topic}", f"{name} {more}") if name and more else (f"{query} {topic}".strip(), name and f"{name} {topic}")) if x)]
    lists = await asyncio.gather(*(web_search(client, f"{q} site:{s}", days) for q, s in asks))
    sites = [s for _, s in asks]
    inside = lambda u, s: ("." + (urlsplit(u).hostname or "")).endswith("." + s)
    lists = [[h | {"own": s} for h in l if inside(h["url"], s) and not foreign(h["url"]) and not re.search(r"\?.*(?:format=json|search)|^https?://(?:api|lists?|groups)\.|/archives/public/|public-comments", h["url"], re.I)][:5] for l, s in zip([docs] * len(set(sites)) + lists, list(dict.fromkeys(sites)) + sites)]
    return [h for group in zip_longest(*lists) for h in group if h]


async def maker_pages(client, query, kind, days):
    """The maker's own pages of the kind a role needs. Which site is the maker's shows in what comes up for the product's documentation,
    which is quicker than looking it up and also right for a company that was bought by another."""
    name = max(phrases(subject_of(query)), key=len, default="")
    if not name:
        return []
    docs, sites = await gather(PROVIDER_SECONDS, web_search(client, f"{name} official documentation", None), asyncio.wait_for(own_sites(client, query), 3))
    sites = makers(name, docs or []) or sites or []
    lists = await asyncio.gather(*(web_search(client, f"{name} {ask} site:{s}", days) for s in sites[:2] for ask in ASK[kind]))
    inside = lambda u: next((s for s in sites if ("." + (urlsplit(u).hostname or "")).endswith("." + s)), None)
    got = dedupe([h | {"own": inside(h["url"])} for group in zip_longest(*lists, docs or []) for h in group if h and inside(h["url"]) and not foreign(h["url"])])
    rank = lambda h: 2 * kind_of_page(h["url"], kind, query) + names_product(h["url"], h["title"], query) - 2 * aside(h["url"])
    for h in got:  # what follows the "?" says where a visitor came from, or picks a language: the plain address shows the page as everyone sees it
        if kind_of_page(h["url"], kind, query):
            h["url"] = h["url"].split("?")[0].split("#")[0]
    return dedupe(sorted(got, key=lambda h: -rank(h)))[:9]


def region_free(asked, final):
    """The address asked for when the site only sent us on to its page for our own country: /connect/pricing, not /in/connect/pricing."""
    a, b = urlsplit(asked), urlsplit(final)
    return asked if a.netloc == b.netloc and a.path != b.path and re.sub(r"^/(?:[a-z]{2}[-_])?[a-z]{2}(?=/)", "", b.path, flags=re.I).rstrip("/") == a.path.rstrip("/") else final


def same_text(hits):
    """Drops a page already in the list under another address."""
    seen, out = set(), []
    for h in hits:
        p = h.get("page")
        k = (urlsplit(h["url"]).hostname, p.title, len(p.text), p.text[:2000]) if p and p.text else id(h)
        if urlsplit(h["url"]).netloc.endswith("wikipedia.org"):
            if re.match(r"/wiki/(?:User|Talk|User_talk|Wikipedia|Draft|Template)(?:_talk)?:", urlsplit(h["url"]).path):
                continue  # a discussion about an article is not the article
            k = p.title if p and p.text else k
        if p and p.text and p.title and any(o["page"].title == p.title and canon(o["url"])[:3] == canon(h["url"])[:3] and abs(len(o["page"].text) - len(p.text)) < .03 * len(p.text) for o in out if o.get("page")):
            continue  # one page, asked for with other options in its address
        if k not in seen:
            seen.add(k); out.append(h)
    return out


def family(title):
    """Titles that differ only by year or version belong together."""
    if not re.search(r"\b(?:19|20)\d\d\b|\bv(?:ersion)? ?\d", title, re.I):
        return None
    t = re.sub(r"\b(?:19|20)\d\d(?:[-/]\d\d(?:\d\d)?)?\b|\bv(?:ersion)? ?\d[\d.]*", " ", title.lower())
    t = " ".join(words(t))
    return t if len(t) > 8 else None


def kind_words(query):
    """What someone is said to be: "explorer", "architect"."""
    things = r"(?:riv|tow|wat|lett|numb|pap|cent|theat|aft|ov|und|lat|earli|form|oth|wheth|long|high|larg|old|newer|chapt|pow|comput|ev|nev|quart|summ|wint)er|prior|major|minor|for|or|nor|per|her|project|object|respect|effect|subject"
    return " ".join(w for w in re.findall(r"\b(?:\w+(?:er|or|ist|ian|ect)|queen|king|pilot|saint)\b", query) if not re.fullmatch(things, w))[:60]


async def read_all(fetcher, hits, account, seconds, tell=quiet):
    async def one(h):
        h["page"] = await fetcher.page(h["url"], account)
        if h["page"].url != h["url"]:
            fetcher.also(h["page"], account)
        tell("read", urlsplit(h["url"]).hostname)
    tasks = {asyncio.create_task(one(h)): h for h in hits}
    if not tasks:
        return
    began = time.monotonic()
    top = max((h.get("reference") or 0 for h in hits), default=0)
    main = [t for t, h in tasks.items() if h.get("original") or top and (h.get("reference") or 0) >= top - .3]  # a guess that does not exist must not end the wait for one that does
    if main:  # the document asked for matters most, so the rest get only a little longer
        await asyncio.wait(main, timeout=seconds)
    done, late = await asyncio.wait(tasks, timeout=min((.1 if any(h.get("original") and h.get("date") and h.get("page") and h["page"].slices for h in hits) else 1.5) if any(h.get("original") for h in hits) else 4, max(0, seconds - (time.monotonic() - began))) if main else seconds)
    for t in late:
        t.cancel()
    await asyncio.gather(*late, return_exceptions=True)
    for t in late:
        if plain := fetcher.interim.pop(fetcher.key(tasks[t]["url"].split("#")[0], account), None):
            tasks[t]["page"] = plain
    for t in done:
        if e := t.exception():
            tasks[t]["error"] = getattr(e, "code", "internal")


async def gather(seconds, *jobs):
    """The results of the jobs that finished in time, None for the others."""
    tasks = [asyncio.ensure_future(j) for j in jobs]
    try:
        await asyncio.wait(tasks, timeout=seconds)
        return [t.result() if t.done() and not t.cancelled() and not t.exception() else None for t in tasks]
    finally:
        for t in tasks:
            t.cancel()


def too_broad(h, query, hits):
    """True for the article on a country or a company when the question asks something particular of it that another page is called after:
    "federal minimum wage United States" is answered by a page on the minimum wage."""
    if h["reference"] >= 1.5 or asked_kinds(query):
        return False
    rest = set(words(query)) - set(words(h["title"]))
    return len(rest) > 1 and any(not k.get("reference") and k.get("page") and len(rest & set(words(k["name"]))) >= .5 * len(rest) and len(rest & set(words(k["name"]))) > 1 for k in hits)


def on_the_day(url, when, day, text=""):
    """How surely a page was published when a release came out: 2 by its date or its address (/weblog/2023/apr/03/), 1 by the day at its top, 0 otherwise.
    What people write in a tracker or a forum that day is no announcement."""
    if re.search(r"/(?:issues?|discussions?|pulls?|comments?|threads?|questions|topics?|t|r)/|//(?:forums?|discuss|community|groups)\.", url, re.I):
        return 0
    if when and abs((dt.date.fromisoformat(when) - dt.date.fromisoformat(day)).days) <= 3:
        return 2
    y, m, d = day.split("-")
    if re.search(rf"/{y}[/-](?:{m}|{int(m)}|{MONTH_NAMES[int(m) - 1][:3]}\w*)[/-](?:{d}|{int(d)})(?!\d)", url, re.I):
        return 2
    return int(bool(written(day).search(text[:700])))


def telling(out, query, most=6):
    """The results without those that would only cost a reader more: a copy of a better one, or a page that never mentions what is asked about when a better one does."""
    kept, named = [], False
    for x in out[:most]:
        p = x[1].get("page")
        if p and p.slices:
            other = lambda k: x[1].get("release") and k[1].get("release") and x[1]["release"] != k[1]["release"]  # announcements of two releases share whole paragraphs
            if any(repeats(p, k[1]["page"]) for k in kept if k[1].get("page") and not other(k)):
                continue
            lacks = bool(missing_names(p, query))
            if lacks and named and not (x[1].get("original") or x[1].get("release") or x[1].get("own")):
                continue
            named = named or not lacks
        kept.append(x)
    return kept


def worth_reading(out):
    """Without pages whose first part repeats that of a better one, and, once two of the maker's pages are in hand, without other people's."""
    if len(own := [x for x in out if not x[1].get("sibling")]) > 1:
        out = own  # another product's prices are worse than none
    kept, told, rest, seen = [], [], list(out), set()
    while rest:  # after the best page, one that meets needs no page so far has met goes before one a little better
        x = rest.pop(max(range(len(rest)), key=lambda n: rest[n][0] + (.25 * len(set(rest[n][1].get("met") or ()) - seen) if kept else 0)))
        seen |= set(x[1].get("met") or ())
        said = set(words(x[1]["part"].content)) if x[1].get("part") else set()
        if said and any(len(said & t) >= .8 * min(len(said), len(t)) for t in told):
            continue
        if kept and x[1].get("own") and aside(x[2]["url"]):
            continue
        if sum(bool(y[1].get("own") and y[1].get("part")) for y in kept) > 1 and not (x[1].get("own") and said):
            continue
        kept.append(x)
        told.append(said)
    full = [x for x in kept if x[1].get("part")]
    return (full if len(full) > 1 else full + [x for x in kept if not x[1].get("part")][:2 - len(full)])[:3]


ASKED_AS = OrderedDict()  # which role a page was found for, so that opening it with the same question shows that role's part


def asked_as(url, query):
    return ASKED_AS.get((canon(url), query))


def glance(page, query, role, dates):
    """(the id of the part that answers best, the line that answers best)"""
    first = outline(page, query, 1)
    return first[0]["slice_id"] if first else "", best_sentence(page, f"{query} {role or ''}".strip(), dates)


async def find(fetcher, query, role=None, max_age_days=None, search_url=None, account=None, seconds=None, tell=quiet):
    began, newest = time.monotonic(), False
    if account and not account["login_url"]:  # a cookie says nothing about where it belongs, and no other site may see it
        account = {**account, "site": search_url} if search_url else None
    work = kind_of(role) if not search_url and phrases(subject_of(query)) else None  # a role whose needs are known, asking about something with a name
    left = lambda: max(.5, 15.5 - (time.monotonic() - began))  # ranking still has to fit in after reading
    if search_url:
        hits = await site_search(fetcher, search_url, query, account)
        if role:
            # A site's search may need every word to match, so the subject is also tried with one word of the role at a time.
            subject = " ".join(w for w in re.findall(r"[\w'\-]+", query) if words(w) and not set(words(w)) & ASKING)
            each = sorted({w for w in re.findall(r"[a-z][a-z\-]{3,}", role.lower()) if role_words(w)}, key=len, reverse=True)[:4]
            lists = [hits, *await asyncio.gather(*(site_search(fetcher, search_url, q, account) for q in [f"{query} {role}", *(f"{subject} {w}" for w in each)]))]
            hits = [h for group in zip_longest(*lists) for h in group if h]
    else:
        asks = [web_search(fetcher.client, query, max_age_days, tell)]
        if role and not work:
            asks.append(web_search(fetcher.client, f"{query} for {role}", max_age_days))
        newest = bool(NEWEST.search(query))
        if (topic := role_topic(role)) and not work:
            asks.append(web_search(fetcher.client, f"{subject_of(query)} {topic}", max_age_days))
        if work:
            asks.append(web_search(fetcher.client, f"{subject_of(query)} {ASK[work][0]}", max_age_days))
        prize, paper, report, news, own, *lists = await gather(GATHER_SECONDS, laureates(fetcher.client, query), titled(fetcher.client, query), filings(fetcher.client, query), announcements(fetcher.client, query),
                                                       maker_pages(fetcher.client, query, work, max_age_days) if work else first_hand(fetcher, query, role_topic(role) or "", max_age_days, role_topic(role, 1) or ""), *asks)
        lists = [l for l in lists if isinstance(l, list)]
        hits = referenced(query) + (prize or []) + (paper if isinstance(paper, list) else []) + (report if isinstance(report, list) else []) + (news if isinstance(news, list) else [])
        if not hits and not role and not re.search(r"[\"“][^\"“”]{12,}[\"”]", query):
            hits = encyclopedia(query)
            if asked_kinds(query):  # a place or body that is only named beside the thing asked about: the park service, the country a river is in
                hits = [h for h in hits if h["reference"] >= .5]
        if isinstance(own, list) and not report and not news:
            hits += own
        hits += [h for group in zip(*[l + [None] * (12 - len(l)) for l in lists]) for h in group if h]
        if role:
            ours = {h["own"] for h in hits if h.get("own")} or makers(max(phrases(query), key=len, default=""), hits)  # the lookup may have been too slow
            for h in hits:
                if site := next((s for s in ours if ("." + (urlsplit(h["url"]).hostname or "")).endswith("." + s)), None):
                    h["own"] = site
            hits = [h for h in hits if not (foreign(h["url"]) and (h.get("own") or maker(h["url"], query)))]  # the same page in another language
            if work and ours and not own and left() > 9:  # the maker is known only now
                late = await web_search(fetcher.client, f"{subject_of(query)} {ASK[work][0]} site:{sorted(ours)[0]}", max_age_days)
                hits = [h | {"own": sorted(ours)[0]} for h in late if not foreign(h["url"])] + hits
        if newest and not news:  # the search for the maker's announcement was too slow, but the release it is about may be known
            name, site, wanted = looked_up.get((query, dt.date.today())) or (None, None, [])
            for h in hits if name else []:
                host = "." + (urlsplit(h["url"]).hostname or "")
                if (maker(h["url"], name) or site and host.endswith("." + site)) and (r := next((r for r in wanted if re.search(rf"(?<!\d){re.escape(r[0]).replace(chr(92) + '.', '[._-]?')}(?!\d)", urlsplit(h["url"]).path + " " + h["title"])), None)):
                    h["release"] = r
    thing = "" if search_url or role or not asked_kinds(query) else which_thing([f"{h['title']}. {h['snippet']}" for h in hits], query) or ""
    article = lambda name: {"url": "https://en.wikipedia.org/wiki/" + quote(name.replace(" ", "_")), "title": name, "snippet": "", "reference": 1.4}
    if thing:  # "the longest river in X": what the search brought already names it, so its own article is read with the rest
        hits = [article(thing)] + hits
    certain = sum(bool(h.get("original")) for h in hits)
    hits = dedupe(hits)[:certain + 5 if certain else CANDIDATES]  # with the document itself in hand, a few others are enough
    if sure := [h for h in hits if h.get("original") and h.get("date")] if ASKS_TABLE.search(query) and not role else []:
        # The company's own report answers a question about its accounts. Other pages are long too, and are only read when it cannot be.
        tell("reading", len(sure))
        await read_all(fetcher, sure, account, min(seconds or READ_SECONDS, left()), tell)
        if any(h.get("page") and h["page"].slices for h in sure):
            hits = sure
    if hits is not sure:
        tell("reading", len(hits))
        await read_all(fetcher, [h for h in hits if not h.get("page")], account, min(seconds or READ_SECONDS, left()), tell)

    if work and left() > 4:  # the maker's pages link to its limits or price page, which search may have missed
        ours = {h["own"] for h in hits if h.get("own")}
        known = {canon(h["url"]) for h in hits}
        read = [h["page"] for h in hits if h.get("own") and h.get("page")]
        near = links_to(read, work, query, ())
        if work == "engineering" and not any(h.get("own") and h.get("page") and kind_of_page(h["url"], work, query) >= .9 for h in hits):
            near = near[:2] + links_to(read, "finance", query, ())[:2] + near[2:]  # without a page of limits, the plans say how much each allows
        near = [u for u in near if canon(u) not in known and not foreign(u) and any(("." + (urlsplit(u).hostname or "")).endswith("." + s) for s in ours)]
        more = dedupe([{"url": u, "title": "", "snippet": "", "own": next(s for s in ours if ("." + (urlsplit(u).hostname or "")).endswith("." + s))} for u in near[:12]])[:4]
        await read_all(fetcher, more, account, min(4, left() - 2))
        hits += [h for h in more if h.get("page")]

    # A replaced page points at the current one, which search may have missed.
    known = {canon(h["url"]) for h in hits}
    extra = dedupe([{"url": h["page"].superseded_by, "title": "", "snippet": ""} for h in hits
                    if h.get("page") and h["page"].superseded_by and canon(h["page"].superseded_by) not in known])[:4]
    await read_all(fetcher, extra, account, min(4, left()))
    hits += [h for h in extra if h.get("page")]

    if not search_url and not role and not newest and RESEARCH.search(query) and not any(h.get("original") for h in hits) and left() > 5 and (paper := cited_paper(hits)):
        first = next((h for h in hits if canon(h["url"]) == canon(paper)), {"url": paper, "title": "", "snippet": ""})
        if not first.get("page"):
            await read_all(fetcher, [first], account, min(6, left() - 2))
        asked = set(words(query)) - {"paper", "arxiv", "preprint"}
        if (p := first.get("page")) and len(asked & set(words(p.text[:200_000]))) >= .6 * len(asked):
            first["original"] = first["cited"] = True
            hits = [first] + [h for h in hits if h is not first]

    listing = re.compile(r"\b(?:may|can|most (?:often|commonly)) (?:also )?refers? to\b|\bDisambiguation pages\b")

    about = [n for n in phrases(query) if " " in n] or phrases(query)

    def of_one(h, sure=False):  # an article about one person, who has to do with the thing asked about, not a list of people who share a name
        p = h.get("page")
        return p and (sure or any(set(re.findall(r"\w+", n.lower())) <= set(re.findall(r"\w+", p.text.lower())) for n in about)) and not listing.search(p.text[:700] + p.text[-3000:]) and len(re.findall(rf"^- {re.escape(h['title'].split(' (')[0].split()[0])}\b[^\n]*\(", p.text[:3000], re.M)) < 3 and person(p)

    # "Namesake of the longest river in X": the pages found name the river, whose own article says the rest.
    known_as = next((h for h in hits if thing and h["title"] == thing and h.get("reference") and h.get("page") and not listing.search(h["page"].text[:700] + h["page"].text[-3000:])), None)
    if not known_as and not search_url and not role and asked_kinds(query) and left() > 2 and (thing := which_thing([h["page"].text[:60_000] if h.get("page") else h["snippet"] for h in hits], query) or ""):
        known_as = article(thing)
        await read_all(fetcher, [known_as], account, min(4, left()))
        if known_as.get("page") and not listing.search(known_as["page"].text[:700] + known_as["page"].text[-3000:]):
            hits = [known_as] + hits
        else:
            known_as = None
    if known_as:
        about = [thing]

    # "Birth year of the architect who designed X": X's pages name the person, whose own article has the year.
    if not search_url and (kind := asks_about_someone(query)) and left() > 1:
        first = [known_as["page"]] if known_as else []  # the article on the very thing described knows better than pages on others like it
        who = first and await asyncio.to_thread(someone, first, query, kind, thing) or await asyncio.to_thread(someone, [h["page"] for h in hits if h.get("page")], query, kind, thing)
        if who:
            # The article on the thing links to the right one of several people with that name.
            linked = next((u for h in hits if h.get("reference") and h.get("page") for u, text in h["page"].links if who.lower() in text.lower() and re.match(r"https://en\.wikipedia\.org/wiki/[^:]+$", u) and set(words(who)) & set(words(unquote(u.rsplit("/", 1)[-1]).replace("_", " ")))), None)
            own = {"url": linked or "https://en.wikipedia.org/wiki/" + quote(who.replace(" ", "_")), "title": who, "snippet": ""}
            await read_all(fetcher, [own], account, min(5, left()))
            near = []
            if not of_one(own, linked) and left() > 2:  # several people share the name, so the question's words choose
                try:
                    if own.get("page"):  # the list of them links to each one, so nothing has to be searched for
                        near = [{"url": u, "title": unquote(u.rsplit("/", 1)[-1]).replace("_", " "), "snippet": ""} for u, _ in own["page"].links if u.startswith("https://en.wikipedia.org/wiki/") and who.lower().replace(" ", "_") in unquote(u).lower() and ":" not in u.split("/wiki/")[1] and u != own["page"].url]
                        await read_all(fetcher, near := list({h["url"]: h for h in near}.values())[:8], account, min(4, left()))
                    if not any(of_one(h) for h in near):
                        near = [h for h in await asyncio.wait_for(wikipedia(fetcher.client, f'intitle:"{who}" {about[0] if about else ""}', None), min(3, left())) if who.lower() in h["title"].lower()]
                        await read_all(fetcher, near := near[:3], account, min(3, left()))
                except Exception:
                    pass
                own = next((h for h in near if of_one(h)), own)
            if of_one(own, own["url"] == linked):
                same = own["page"].url if urlsplit(own["page"].url).scheme in ("http", "https") else own["url"]
                hits = [h for h in hits if same not in (h["url"], h["page"].url if h.get("page") else "")] + [own | {"person": who}]
    if not search_url:  # where the site sent us is the page's real address, which is the one to cite
        for h in hits:
            if h.get("page") and urlsplit(h["page"].url).scheme in ("http", "https"):
                h["url"] = clean(region_free(h["url"], h["page"].url))
        hits = dedupe(hits)
    hits = [h for h in hits if not h.get("reference") or h.get("page") and not listing.search(h["page"].text[:700] + h["page"].text[-3000:])]  # a guessed article that could not be opened
    hits = [h for h in hits if h.get("error") not in ("not_found", "blocked", "unsupported") or h.get("snippet") and h["error"] == "blocked"]
    hits = same_text(hits)
    if not hits:
        return []

    docs = []
    for h in hits:
        await asyncio.sleep(0)  # lets the other searches go on
        p = h.get("page")
        h["name"] = squash(scrub(p.title if p and p.title and not (h.get("original") and h["title"]) else h["title"])[0]) or h["url"]
        h["when"] = h["date"] if h.get("original") and h.get("date") else (p.date if p else None) or h.get("date")
        docs.append([(words(h["name"]), 4), (words(urlsplit(h["url"]).path), 2), (words(p.text[:150_000] if p else h["snippet"])[:20000], 1)])
    rel, fit = bm25(words(query), docs), bm25(role_words(role), docs)
    label = bm25(role_words(role), [d[:2] for d in docs])  # title and address: what the page is about, not what it mentions
    top_rel, top_fit, top_label = max(rel) or 1, max(fit) or 1, max(label) or 1

    replaced = {}
    for h in hits:
        p = h.get("page")
        if p and any(w["code"] == "outdated" for w in p.warnings):
            replaced[id(h)] = "Superseded: the page says a newer one replaces it."
    groups = {}
    for h in hits:
        if h["when"] and (f := family(h["name"])):
            groups.setdefault((urlsplit(h["url"]).hostname, f), []).append(h)
    for g in groups.values():
        last = max(h["when"] for h in g)
        for h in g:
            if h["when"] < last:
                replaced.setdefault(id(h), f"A newer version dated {last} exists.")

    dates = list(dict.fromkeys(h["release"] for h in hits if h.get("release")))
    looks = {}

    async def look(h):
        if id(h) not in looks:
            looks[id(h)] = await getattr(fetcher, "aside", asyncio.to_thread)(glance, h["page"], query, role, dates)
        return looks[id(h)]

    async def rowed(h):  # the article on a dated event has the very row asked for: "2018 FIFA World Cup" and Belgium's line in its table
        return bool(re.match(r"t\d+[^~+]*~[\d.]+$", (await look(h))[0]))
    exact = set()
    if not search_url and not role and (ASKS_TABLE.search(query) or asks_column(query)):
        for h in [h for h in hits if (h.get("reference") or 0) >= 2 and h.get("page")][:2]:
            if left() > 3 and await rowed(h):
                exact.add(id(h))

    # What each page would tell this role, worked out in the helpers: some of these pages are long.
    read = [h for h in hits if work and h.get("page") and h["page"].slices]
    digested = dict(zip(map(id, read), await asyncio.gather(*(getattr(fetcher, "aside", asyncio.to_thread)(digest, h["page"], work) for h in read))))

    today = dt.date.today()
    announced = {}  # for each release the maker's page that says so on the day, else the first that names the day
    for h in hits:
        if h.get("release") and h.get("page") and written(h["release"][1], 1).search(h["page"].text[:200_000]):
            r = h["release"]
            day_of = lambda x: on_the_day(x["url"], x["when"], r[1], x["page"].text)
            if r not in announced or day_of(h) > day_of(announced[r]):
                announced[r] = h
    out, told = [], set()
    for i, h in enumerate(hits):
        p, when = h.get("page"), h["when"]
        age = (today - dt.date.fromisoformat(when)).days if when else None
        if max_age_days and age is not None and age > max_age_days:
            continue
        t = trust(p) if p else .35
        if h.get("original") and p:
            t = max(t, .9)
        score = rel[i] / top_rel + .25 * (1 - i / len(hits)) + (.9 if search_url else .5) * t
        if role:
            score += (1 if search_url else .5) * fit[i] / top_fit + .6 * label[i] / top_label
        if age is not None:
            score += .2 * max(0, 1 - age / 1095)
        elif max_age_days:
            score -= .3
        if newest and when and (limit := as_of(query)) and when > limit and not h.get("release"):
            score -= .4  # written after the day the question is about
        if p and RANKED_LIST.search(p.title):  # many such lists agree with each other because none of them tried anything
            score -= 0 if p.signals.get("tested") else .7
        if p and p.signals.get("affiliate") and t < .5:
            score -= 1  # it earns from what it recommends, so a page without that interest goes first
        if re.search(r"/(?:msg|thrd?|mail)\d+\.html?$|/pipermail/", urlsplit(h["url"]).path):
            score -= .4  # one message of a mailing list, not the page it talks about
        elif re.search(r"\.(?:txt|csv|xml|json)$", h["url"]) and any(k is not h and k.get("page") and re.sub(r"\.\w+$", "", k["url"]) == h["url"].rsplit(".", 1)[0] for k in hits):
            score -= .3  # the same page exists in its usual form
        if h.get("error") and not p and not search_url and not h.get("original"):
            score -= 1  # nobody could read it just now, so the reader would most likely get nothing
        why = []
        if not search_url:
            if h.get("release") and announced.get(h["release"]) is h:
                when = when or h["release"][1]  # it has no date of its own, but it names this day as that of the release
                told.add(h["release"])
                score += 3
                why.append(f"The maker's own page for {h['release'][0]}.")
            elif dates and p and any(written(day, 1).search(p.text[:200_000]) and re.search(rf"(?<![\d.]){re.escape(cycle)}(?!\d)", p.text[:200_000]) for cycle, day in dates):
                score += 1  # it states the day, which not every page about a release does
            if h.get("person"):
                score += 4
                why.append(f"About {h['person']}, whom the question describes.")
            if newest and p and maker(h["url"], query) and "history" not in told and not dates and release_rows(p, query):
                told.add("history")
                score += 3
                why.append("The maker's own list of releases.")
            if h.get("original") and (p or h.get("date")):  # a filing is known to exist even when it is slow to read
                score += 2 if h.get("date") else 1
                why.append("The original document.")
            elif maker(h["url"], query):
                score += .6 if newest or role else .35
            if "prize" in h and p:  # the laureate the question describes
                score += 3 - h["prize"]
            elif h.get("own") and p:
                score += (.8 if role else .4) + .5 * bool(key_lines(p, query))
            if p and not role and not newest and asked_kinds(query):
                score += (.6 if h.get("own") or h.get("reference") else .15) if key_lines(p, query) else -.4 if h.get("own") else 0  # the place's own page only helps when it says when it opened
            if h.get("reference") and p and too_broad(h, query, hits):
                score -= .6
            elif h.get("reference") and p:
                score += (.8 if asked_kinds(query) else .3) * h["reference"] * (.3 if newest else 1)
                t = max(t, .7)
                if id(h) in exact:
                    score += 1.5
        if h.get("own") and p and not role and not search_url and (asked := set(words(query))):
            score += .6 * len(asked & set(words(re.sub(r"[-_/.]", " ", urlsplit(h["url"]).path) + " " + h["name"]))) / len(asked)  # of a body's many pages, the one named like the question
        ours = not role or concerns(h, query)
        if work:  # what its first part would hold decides, and whether it is the maker's page on it for the whole product
            met, part = digested.get(id(h), ((), None))
            fits, whose = kind_of_page(h["url"], work, query), names_product(h["url"], h["name"], query)
            mine = h.get("own") or maker(h["url"], query)
            score -= .5 * rel[i] / top_rel + .3 * fit[i] / top_fit + .4 * label[i] / top_label  # words matter less here
            score -= .1 * bool(re.search(r"^/(?:[a-z]{2}-(?!us)[a-z]{2}|in|uk|au|ca|gb)/", urlsplit(h["url"]).path, re.I))  # the page for one country
            score += (1.2 if mine else .4) * len(met) / len(NEEDS[work]) + (1.8 * fits if mine else 0) - .9 * aside(h["url"]) - (0 if whose else .1 if fits == 1 else .7)
            h["part"], h["met"] = part, met
            h["sibling"] = mine and not whose and fits < 1  # "/s3/pricing" when Lambda is asked about
        elif role and p and not search_url and (h.get("own") or maker(h["url"], query)):
            # The maker's standing page on what the role needs ("/lambda/pricing/") serves better than its posts and announcements.
            path = re.sub(r"(?:/index)?\.\w{2,4}$", "", urlsplit(h["url"]).path)
            last = re.sub(r"(?<=[a-z])(?=[A-Z])|[-_]", " ", path.strip("/").rsplit("/", 1)[-1])  # "ServiceQuotas", "security-model"
            if re.search(r"/(?:blogs?|news|whats-new|press|events?|posts?|answers|questions|community|resources/insights)(?:/|$)", path, re.I) or re.match(r"(?:\w*blogs?|\w*community|forums?|discuss)\.", urlsplit(h["url"]).hostname or ""):
                score -= .9
            elif ours and set(words(last)) & set(words(role_topic(role) or "")):
                # "Amazon S3 quotas" is about all of it, "Amazon S3 Tables quotas" only about a part.
                part = set(words(last)) - set(role_words(role)) - set(words(query)) - {"index", "overview", "guide", "general", "service", "page"}
                score += .9 if not part else .3 if len(part) == 1 else .1
        if role and not work and p and not search_url and not ours:
            score -= .5  # "Azure security benchmark" is not about Azure Functions
        if id(h) in replaced and not (h.get("original") and h.get("date") or h.get("release") in told):  # the period asked for, though newer ones exist
            score -= 1.2
            why.append(replaced[id(h)])
        if p and not p.slices:
            score -= 1.5  # nothing on it can be opened
        if p:
            codes = {w["code"] for w in p.warnings}
            if "injection" in codes:
                why.append("Hidden or planted AI instructions were removed.")
            if "login_required" in codes:
                score -= .2
                why.append("Needs a sign-in.")
        out.append((score, h, {"url": h["url"], "title": h["name"][:100], "date": when, "trust": t, "why": why}))
    out.sort(key=lambda x: -x[0])
    if not search_url:  # formats differ in what can be read from them, so both were read and the better one stays
        best = {}
        for x in out:
            best.setdefault(one_page(x[1]["url"]), x)
        out = list(best.values())
    if work:
        out = worth_reading(out)
    # A caller reads the first few, so the best page by the organisation itself is among them.
    if (at := next((n for n, x in enumerate(out) if x[1].get("own") and x[1].get("page") and (role or not asked_kinds(query) or key_lines(x[1]["page"], query))), 0)) > 1:
        out.insert(1, out.pop(at))
    if not search_url and not role and not (out and out[0][1].get("original") and out[0][1].get("date")):
        out = await asyncio.to_thread(telling, out, query)
    out = out[:SITE_RESULTS if search_url else RESULTS]

    # The maker's list has the date, and the release's own page says what it is about: that page first, the list second.
    if out and newest and not role and not search_url and (p := out[0][1].get("page")) and maker(out[0][1]["url"], query) and left() > 3:
        rows = await asyncio.to_thread(release_rows, p, query)
        if len(rows) == 1 and (link := page_of_row(p, rows[0])):
            own = {"url": link, "title": "", "snippet": ""}
            await read_all(fetcher, [own], account, min(4, left() - 1))
            if (q := own.get("page")) and q.slices and await asyncio.to_thread(key_lines, q, query, dates):
                out = [x for x in out if canon(x[1]["url"]) != canon(link)]
                out.insert(0, (out[0][0] + 1, own | {"release_page": True}, {"url": link, "title": (q.title or link)[:100], "date": q.date, "trust": max(trust(q), .7), "why": ["The maker's own page for this release."]}))

    async def certain():
        """How many results are worth a reader's time: when the first is the very source asked for, the others only cost more to read."""
        h = out[0][1]
        p = h.get("page")
        if h.get("release_page"):
            return 2
        if newest and p and not search_url and not role:
            return 1 if "history" in told and key_lines(p, query, dates) else 2 if h.get("release") in told else len(out)
        if search_url or role or newest or not p or left() < 4:
            return len(out)
        if "prize" in h:
            return max(1, sum("prize" in x[1] and x[1].get("page") is not None for x in out[:2]))
        if id(h) in exact:
            return 1
        if (h.get("reference") or h.get("original") and h.get("date")) and ASKS_TABLE.search(query):
            if await rowed(h):
                return 1
        if (h.get("own") or maker(h["url"], query)) and re.match(r"t\d+[^~+]*~", (await look(h))[0]):
            return 2  # the body's own table has the row
        return 2 if h.get("original") else len(out)
    if out:
        del out[await certain():]

    async def reason(h, r):
        p = h.get("page")
        line = (await look(h))[1] if p and (id(h) in looks or left() > 1) and len(p.text) < 400_000 else scrub(squash(h["snippet"]))[0]
        r["why"] = " ".join(r["why"] + [line or "Matches the words in the query."])[:80]
    await asyncio.gather(*(reason(h, r) for _, h, r in out))
    if role:
        for *_, r in out:
            ASKED_AS[canon(r["url"]), query] = role
            ASKED_AS.move_to_end((canon(r["url"]), query))
        while len(ASKED_AS) > 2000:
            ASKED_AS.popitem(last=False)
    return [r for *_, r in out]
