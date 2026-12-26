"""find: gathers candidate pages, reads them, then ranks them on what they say."""
import asyncio
import datetime as dt
import json
import logging
import os
import re
import shutil
import time
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from .page import DATE, parse_date, squash
from .rank import best_sentence, bm25, role_topic, role_words, trust, words
from .safety import scrub
from .works import referenced, titled

log = logging.getLogger("engine")
READ_SECONDS = 9
SEARCH_SECONDS = 7  # for a site's own search
CANDIDATES = 14


# ---------- general web search. Each provider returns [{url, title, snippet}] ----------
async def tavily(client, query, days):
    """Uses TAVILY_API_KEY, else the signed-in `tvly` program, else Tavily's low no-key allowance."""
    key = os.environ.get("TAVILY_API_KEY")
    if not key and (tvly := shutil.which("tvly")):
        for wait in (.6, 0):  # one retry: a brief refusal is common when several searches run at once
            try:
                return await signed_in(tvly, query, days)
            except Exception as e:
                log.warning("tvly search failed: %s", type(e).__name__)
                if isinstance(e, asyncio.TimeoutError):
                    break
                await asyncio.sleep(wait)
    head = {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}
    body = {"query": query[:390], "max_results": 10}
    if days:
        body["start_date"] = str(dt.date.today() - dt.timedelta(days=days))
    r = await client.post("https://api.tavily.com/search", json=body, headers=head, timeout=7)
    r.raise_for_status()
    return tavily_hits(r.json())


def tavily_hits(data):
    return [{"url": x["url"], "title": x.get("title") or "", "snippet": x.get("content") or ""} for x in data.get("results", [])]


async def signed_in(tvly, query, days):
    # The question goes in through stdin ("-"), so it can never be read as an option.
    args = ["search", "--json", "--max-results", "10"]
    if days:
        args += ["--start-date", str(dt.date.today() - dt.timedelta(days=days))]
    p = await asyncio.create_subprocess_exec(tvly, *args, "-", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(p.communicate((" ".join(query.split())[:390] + "\n").encode()), 6)
    finally:
        if p.returncode is None:
            p.kill()
            await p.wait()
    if p.returncode:
        raise RuntimeError("tvly failed")
    return tavily_hits(json.loads(out))


async def wikipedia(client, query, days):
    r = await client.get("https://en.wikipedia.org/w/api.php", timeout=6, params={
        "action": "query", "list": "search", "srsearch": query[:290], "format": "json", "srlimit": 8})
    r.raise_for_status()
    return [{"url": "https://en.wikipedia.org/wiki/" + x["title"].replace(" ", "_"), "title": x["title"],
             "snippet": BeautifulSoup(x.get("snippet", ""), "lxml").get_text()} for x in r.json()["query"]["search"]]


PROVIDERS = [tavily, wikipedia]  # tried in order until one answers


def quiet(*_):
    """Used when nobody is listening to the progress of a search."""


async def web_search(client, query, days, tell=quiet):
    for p in PROVIDERS:
        try:
            if hits := await p(client, query, days):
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
        from urllib.parse import quote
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
    return (u.hostname or "").removeprefix("www."), u.port, u.path.rstrip("/") or "/", urlencode(sorted(q))


def dedupe(hits):
    seen, out = set(), []
    for h in hits:
        if h["url"].startswith(("http://", "https://")) and (k := canon(h["url"])) not in seen:
            seen.add(k); out.append(h)
    return out


def maker(url, query):
    """True when the site carries a name from the question, like github.com for GitHub Actions."""
    labels = (urlsplit(url).hostname or "").removeprefix("www.").split(".")
    names = set(re.findall(r"[a-z0-9\-]{3,}", query.lower()))
    return len(labels) > 1 and labels[-2] in names


def same_text(hits):
    """Drops a page already in the list under another address."""
    seen, out = set(), []
    for h in hits:
        p = h.get("page")
        k = (urlsplit(h["url"]).hostname, p.title, len(p.text), p.text[:2000]) if p and p.text else id(h)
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


async def read_all(fetcher, hits, account, seconds, tell=quiet):
    async def one(h):
        h["page"] = await fetcher.page(h["url"], account)
        tell("read", urlsplit(h["url"]).hostname)
    tasks = {asyncio.create_task(one(h)): h for h in hits}
    if not tasks:
        return
    done, late = await asyncio.wait(tasks, timeout=seconds)
    for t in late:
        t.cancel()
    await asyncio.gather(*late, return_exceptions=True)
    for t in late:
        if plain := fetcher.interim.pop(fetcher.key(tasks[t]["url"].split("#")[0], account), None):
            tasks[t]["page"] = plain
    for t in done:
        if e := t.exception():
            tasks[t]["error"] = getattr(e, "code", "internal")


async def find(fetcher, query, role=None, max_age_days=None, search_url=None, account=None, seconds=None, tell=quiet):
    began = time.monotonic()
    left = lambda: max(.5, 16.5 - (time.monotonic() - began))  # ranking still has to fit in after reading
    if search_url:
        hits = await site_search(fetcher, search_url, query, account)
        if role:
            hits += await site_search(fetcher, search_url, f"{query} {role}", account)
    else:
        asks = [web_search(fetcher.client, query, max_age_days, tell)]
        if role:
            asks.append(web_search(fetcher.client, f"{query} for {role}", max_age_days))
        if topic := role_topic(role):
            asks.append(web_search(fetcher.client, f"{query} {topic}", max_age_days))
        paper, *lists = await asyncio.gather(titled(fetcher.client, query), *asks, return_exceptions=True)
        lists = [l for l in lists if isinstance(l, list)]
        hits = referenced(query) + (paper if isinstance(paper, list) else [])
        hits += [h for group in zip(*[l + [None] * (12 - len(l)) for l in lists]) for h in group if h]
    hits = dedupe(hits)[:CANDIDATES]
    tell("reading", len(hits))
    await read_all(fetcher, hits, account, min(seconds or READ_SECONDS, left()), tell)

    # A replaced page points at the current one, which search may have missed.
    known = {canon(h["url"]) for h in hits}
    extra = dedupe([{"url": h["page"].superseded_by, "title": "", "snippet": ""} for h in hits
                    if h.get("page") and h["page"].superseded_by and canon(h["page"].superseded_by) not in known])[:4]
    await read_all(fetcher, extra, account, min(4, left()))
    hits += [h for h in extra if h.get("page")]
    hits = [h for h in hits if h.get("error") not in ("not_found", "blocked", "unsupported") or h.get("snippet") and h["error"] == "blocked"]
    hits = same_text(hits)
    if not hits:
        return []

    docs = []
    for h in hits:
        p = h.get("page")
        h["name"] = squash(scrub(p.title if p and p.title else h["title"])[0]) or h["url"]
        h["when"] = (p.date if p else None) or h.get("date")
        docs.append([(words(h["name"]), 4), (words(urlsplit(h["url"]).path), 2), (words(p.text if p else h["snippet"])[:20000], 1)])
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
        newest = max(h["when"] for h in g)
        for h in g:
            if h["when"] < newest:
                replaced.setdefault(id(h), f"A newer version dated {newest} exists.")

    today = dt.date.today()
    out = []
    for i, h in enumerate(hits):
        p, when = h.get("page"), h["when"]
        age = (today - dt.date.fromisoformat(when)).days if when else None
        if max_age_days and age is not None and age > max_age_days:
            continue
        t = trust(p) if p else .35
        if h.get("original") and p:
            t = max(t, .9)
        score = rel[i] / top_rel + .25 * (1 - i / len(hits)) + .5 * t
        if role:
            score += .5 * fit[i] / top_fit + .6 * label[i] / top_label
        if age is not None:
            score += .2 * max(0, 1 - age / 1095)
        elif max_age_days:
            score -= .3
        why = []
        if not search_url:
            if h.get("original") and p:
                score += 1
                why.append("The original document.")
            elif maker(h["url"], query):
                score += .35
        if id(h) in replaced:
            score -= 1.2
            why.append(replaced[id(h)])
        if p:
            codes = {w["code"] for w in p.warnings}
            if "injection" in codes:
                why.append("Hidden or planted AI instructions were removed.")
            if "login_required" in codes:
                score -= .2
                why.append("Needs a sign-in.")
        line = best_sentence(p, query + " " + (role or "")) if p else scrub(squash(h["snippet"]))[0]
        why.append(line or "Matches the words in the query.")
        out.append((score, {"url": h["url"], "title": h["name"][:300], "date": when, "trust": t, "why": " ".join(why)[:300]}))
    out.sort(key=lambda x: -x[0])
    return [r for _, r in out[:10]]
