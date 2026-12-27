"""Fetches pages safely: public addresses only, sizes capped, sign-ins kept to their own host."""
import asyncio
import hashlib
import ipaddress
import json
import logging
import math
import os
import random
import re
import socket
import time
from urllib.parse import urljoin, urlsplit
from contextlib import aclosing

import httpx
from bs4 import BeautifulSoup

from .page import Page, parse_html, parse_pdf, parse_text
from .workers import IDLE, LATER, NOW, SMALL, SOON, Workers

log = logging.getLogger("engine")
MAX_BYTES = 2_000_000 if SMALL else 40_000_000
MAX_PDF_BYTES = 8_000_000 if SMALL else MAX_BYTES
KEPT_BYTES = 6_000_000 if SMALL else math.inf  # of pages kept for the next question
TTL = 300
CALL_SECONDS = 18.5  # the contract allows 20 for a call
LARGE_SECONDS = 55  # and 60 for a large source
LARGE_BYTES = 3_000_000
FETCH_SECONDS = 12  # for one page to arrive, sign-in and redirects included
AGAIN = 3  # seconds without a single byte before a page is asked for once more
PDF_SECONDS = 90  # half a PDF is no use, so its download goes on and the next call finds it ready
REFUSAL = re.compile(r"(?:don['’]t|do not) have permission to access|^\s*access (?:to this page has been )?denied|verify(?:ing)? (?:that )?you are (?:a )?human|enable javascript and cookies to continue|checking (?:if the site connection is secure|your browser before)|^\s*just a moment\.\.\.", re.I | re.M)
AGENT = "Mozilla/5.0 (compatible; AxiomSearch/1.0; search engine for AI agents)"


class EngineError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message

    def __reduce__(self):  # so that it survives the trip back from a helper process
        return type(self), (self.code, self.message)


async def check_url(url):
    try:
        u = urlsplit(url)
        host, port = u.hostname, u.port
    except ValueError:
        raise EngineError("unsupported", "That is not a valid URL.")
    if u.scheme not in ("http", "https") or not host:
        raise EngineError("unsupported", "Only http and https URLs are supported.")
    if os.environ.get("ENGINE_ALLOW_PRIVATE") == "1":
        return
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise EngineError("not_found", "That host does not exist.")
    if any(not ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise EngineError("blocked", "Private network addresses are not allowed.")


def check_peer(r):
    """The name was looked up once for the check and once more to connect. The second answer must be public too."""
    if os.environ.get("ENGINE_ALLOW_PRIVATE") == "1" or not (line := r.extensions.get("network_stream")):
        return
    there = line.get_extra_info("server_addr")
    if there and not ipaddress.ip_address(str(there[0]).split("%")[0]).is_global:
        raise EngineError("blocked", "Private network addresses are not allowed.")


def origin(url):
    u = urlsplit(url)
    return u.scheme, u.hostname, u.port or (443 if u.scheme == "https" else 80)


def home_of(account, url):
    """The one site that sign-in details are for: that of the sign-in page, else of the search they came with, else the page asked for."""
    return origin(account["login_url"] or account.get("site") or url)


class Fetcher:
    def __init__(self):
        from .browser import Browser
        self.cache, self.jars, self.locks, self.interim, self.going, self.jobs, self.browser = {}, {}, {}, {}, {}, {}, Browser()
        self.workers = Workers()
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5), headers={
            "User-Agent": AGENT, "Accept": "text/html,application/xhtml+xml,application/pdf,text/markdown,*/*;q=0.5",
            "Accept-Language": "en"}, limits=httpx.Limits(max_connections=60))

    async def close(self):
        for job in list(self.going.values()):
            job.cancel()
        await self.client.aclose()
        await self.browser.close()
        self.workers.stop()

    async def raw(self, url, account=None, method="GET", data=None, jar=None, until=None, job=None):
        """Follows redirects by hand so every hop is checked and cookies stay on their origin.
        `until` is a time by the event loop's clock. A page still arriving then is cut there, and `job` says so."""
        body, head = bytearray(), None
        try:
            async with asyncio.timeout_at(until or asyncio.get_running_loop().time() + FETCH_SECONDS) as limit, aclosing(self.receive(url, account, method, data, jar)) as pieces:
                longer = asyncio.get_running_loop().time() + PDF_SECONDS
                async for head, chunk in pieces:
                    if job is not None:
                        job["started"] = True
                    if longer and job is not None and "pdf" in head[2]:
                        limit.reschedule(longer)
                        longer = None
                        job["large"] = head[4] > LARGE_BYTES
                    body += chunk
                    if SMALL and "pdf" in head[2] and max(len(body), head[4]) > MAX_PDF_BYTES:
                        raise EngineError("unsupported", f"This PDF is larger than {MAX_PDF_BYTES // 1_000_000} MB, which is the most this small server reads. Axiom reads it when it runs on your own computer.")
                    if len(body) > (MAX_PDF_BYTES if "pdf" in head[2] else MAX_BYTES):
                        break
        except TimeoutError:
            if job is None or len(body) < 1000 or "pdf" in head[2]:
                raise httpx.ReadTimeout("The page took too long.")
            job["cut"] = True
        url, status, ctype, enc, _ = head
        return url, status, ctype, bytes(body), enc

    async def receive(self, url, account, method, data, jar):
        """Yields (address, status, type, encoding, announced size) with each piece of the page."""
        home = home_of(account, url) if account else None
        waited, gentle = 0, bool(re.search(r"\.(?:wikipedia|wikidata)\.org$", urlsplit(url).hostname or ""))  # refuses a caller who asks for many pages at once
        for _ in range(8):
            await check_url(url)
            headers = {}
            if home and origin(url) == home:
                bits = [account["cookie"]] if account["cookie"] else []
                bits += [f"{k}={v}" for k, v in (jar or {}).items()]
                if bits:
                    headers["Cookie"] = "; ".join(bits)
            self.client.cookies.clear()
            async with self.client.stream(method, url, headers=headers, data=data) as r:
                check_peer(r)
                if home and origin(url) == home and jar is not None:
                    for c in r.headers.get_list("set-cookie"):
                        k, _, v = c.split(";")[0].partition("=")
                        jar[k.strip()] = v.strip()
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    if r.status_code in (301, 302, 303):
                        method, data = "GET", None
                    elif data is not None and origin(url) != home:
                        raise EngineError("blocked", "The sign-in form redirected to another site.")
                    continue
                if r.status_code == 429 and waited < (4 if gentle else 1):  # "too many at once" often passes within a second or two
                    waited += 1
                    wait = r.headers.get("retry-after", "")
                    await asyncio.sleep((min(2.5, max(1, int(wait))) if wait.isdigit() else 1.2) * (.7 + .6 * random.random() if gentle else 1))
                    continue
                head = url, r.status_code, r.headers.get("content-type", "").lower(), r.charset_encoding, int(r.headers.get("content-length") or 0)
                yield head, b""
                async for chunk in r.aiter_bytes():
                    yield head, chunk
                return
        raise EngineError("blocked", "The page redirected too many times.")

    async def sign_in(self, account, until):
        key = self.key("", account)
        async with self.locks.setdefault(key, asyncio.Lock()):
            if key in self.jars:
                return self.jars[key]
            jar, login = {}, account["login_url"]
            if login and account["username"]:
                url, _, _, body, enc = await self.raw(login, account, jar=jar, until=until)
                soup = BeautifulSoup(body, "lxml", from_encoding=enc)
                pw = soup.find("input", type="password")
                form = pw and pw.find_parent("form")
                if form and origin(url) == origin(login):
                    data = {i["name"]: i.get("value", "") for i in form.find_all("input", attrs={"name": True})
                            if i.get("type") not in ("submit", "button", "checkbox", "radio")}
                    user = next((i for i in form.find_all("input", attrs={"name": True})
                                 if i.get("type", "text") in ("text", "email", "tel")), None)
                    if user:
                        data[user["name"]] = account["username"]
                    if pw.get("name"):
                        data[pw["name"]] = account["password"]
                    target = urljoin(url, form.get("action") or url)
                    if origin(target) == origin(login):
                        if (form.get("method") or "get").lower() == "post":
                            await self.raw(target, account, "POST", data, jar, until)
            self.jars[key] = jar
            return jar

    @staticmethod
    def key(url, account):
        # Hashed so that no sign-in detail is kept as a readable cache key.
        if account and url and account.get("site") and origin(url) == origin(account["site"]):
            account = {k: v for k, v in account.items() if k != "site"}  # /inspect names no site, and finds the page /find has read
        return url, hashlib.sha256(json.dumps(account, sort_keys=True).encode()).hexdigest() if account else ""

    async def page(self, url, account=None) -> Page:
        url = url.split("#")[0]
        key = self.key(url, account)
        hit = self.cache.get(key)
        if hit and time.monotonic() - hit[0] < TTL:
            return hit[1]
        # One download per page, shared by everyone who asks. It goes on when a caller gives up, so asking again is quick.
        if key not in self.going:
            job = self.going[key] = asyncio.create_task(self.load(url, account, key))
            job.add_done_callback(lambda t: (self.going.pop(key, None), self.jobs.pop(key, None), t.cancelled() or t.exception()))
        job = self.jobs.setdefault(key, {})
        job["readers"] = job.get("readers", 0) + 1
        try:
            return await asyncio.shield(self.going[key])
        finally:
            job["readers"] -= 1

    def also(self, page, account=None):
        """The caller is given the page's final address, so the page is kept under that one too."""
        self.cache.setdefault(self.key(page.url.split("#")[0], account), (time.monotonic(), page))

    def large(self, url, account=None):
        """True while a large PDF is on its way, which the contract gives more time."""
        return self.jobs.get(self.key(url.split("#")[0], account), {}).get("large", False)

    async def twice(self, url, until, job):
        """A connection that hangs is common and says little about the site: when nothing has arrived after a few seconds the page is asked for once more, and the first answer counts."""
        first = asyncio.ensure_future(self.raw(url, None, jar=None, until=until, job=job))
        tries = {first}
        try:
            await asyncio.wait(tries, timeout=AGAIN)
            if first.done() and not (not first.cancelled() and isinstance(first.exception(), httpx.TransportError)) or job.get("started") or re.search(r"\.(?:wikipedia|wikidata)\.org$", urlsplit(url).hostname or ""):
                return await first
            tries.add(asyncio.ensure_future(self.raw(url, None, jar=None, until=until, job=job)))
            while True:
                done, waiting = await asyncio.wait(tries, return_when=asyncio.FIRST_COMPLETED)
                good = next((t for t in done if not t.exception()), None)
                if good or not waiting:
                    return (good or first).result()
                await asyncio.wait(waiting)
        finally:
            for t in tries:
                t.cancel()
            await asyncio.gather(*tries, return_exceptions=True)

    async def load(self, url, account, key) -> Page:
        began = time.monotonic()
        try:
            jar, job, until = None, self.jobs.setdefault(key, {}), asyncio.get_running_loop().time() + FETCH_SECONDS
            if account and origin(url) == home_of(account, url):
                jar = await self.sign_in(account, until)
            final, status, ctype, body, enc = await (self.raw(url, account, jar=jar, until=until, job=job) if account else self.twice(url, until, job))
        except httpx.TimeoutException:
            raise EngineError("internal", "The page took too long to answer.")
        except httpx.HTTPError as e:
            raise EngineError("internal", f"The page could not be fetched ({type(e).__name__}).")
        if status in (404, 410):
            raise EngineError("not_found", f"The site says this page does not exist (HTTP {status}).")
        if body[:5] == b"%PDF-" or "pdf" in ctype:
            page = await self.paper(job, final, body, max(20 if job.get("large") else 3, 15 - (time.monotonic() - began)))  # a large source is given more time, and half of it is no use
        else:
            page = await self.workers.run(self.parse, len(body), final, ctype, body, enc, urgent=lambda: SOON if job.get("readers") else IDLE)
        if page.signals.get("thin") and status < 400 and (left := min(8, 16 - (time.monotonic() - began))) > 2:
            self.interim[key] = page  # used if the caller runs out of time first
            page = await self.rendered(final, page, account, jar, left)
            self.interim.pop(key, None)
        if status in (401, 407):
            page.warn("login_required", f"The site asked for a sign-in (HTTP {status}).")
        elif status >= 400:
            if len(page.text) < 1500:
                raise EngineError("blocked" if status in (403, 429, 451) else "internal", f"The site refused the request (HTTP {status}).")
            page.warn("other", f"The site answered with HTTP {status}.")
        if len(page.text) < 1200 and REFUSAL.search(f"{page.title}\n{page.text}"):  # some sites say no with an ordinary page
            raise EngineError("blocked", "The site refused the request.")
        if job.get("cut"):
            page.warn("partial", "The site was too slow, so only the part that arrived in time was read.")
        if len(body) > MAX_BYTES:
            page.warn("partial", "The page is very large, so only the first part was read.")
        if status < 400:
            if len(self.cache) > 400:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (time.monotonic(), page)
            while SMALL and len(self.cache) > 1 and sum(len(p.raw) for _, p in self.cache.values()) > KEPT_BYTES:
                self.cache.pop(next(iter(self.cache)))
        return page

    async def paper(self, job, url, body, seconds):
        try:
            return await parse_pdf(lambda work, *args: self.workers.run(work, math.inf, *args, urgent=lambda: LATER if job.get("readers") else IDLE), body, url, seconds)
        except Exception:
            raise EngineError("unsupported", "This PDF could not be read.")

    async def aside(self, work, page, *args):
        """work(page, *args) away from the main process when the page is long, so that everyone else's searches go on meanwhile."""
        return await self.workers.run(work, len(page.raw), page, *args, urgent=lambda: NOW)

    async def rendered(self, url, plain, account, jar, seconds):
        cookies = {}
        if account and origin(url) == home_of(account, url):
            for part in account["cookie"].split(";"):
                k, eq, v = part.strip().partition("=")
                if eq:
                    cookies[k] = v
            cookies.update(jar or {})
        try:
            job = asyncio.ensure_future(self.browser.render(url, cookies, seconds, AGENT))
            job.add_done_callback(lambda t: t.cancelled() or t.exception())
            await asyncio.wait({job}, timeout=seconds + 1)
            if not job.done():
                job.cancel()  # not waited for: a tab that hangs can also hang while it closes
                raise TimeoutError
            final, html = job.result()
            await check_url(final)
            page = await self.workers.run(parse_html, len(html), html, final)
        except Exception as e:
            log.warning("browser could not read a page: %s", type(e).__name__)
            return plain
        if page.signals["size"] <= plain.signals["size"]:
            return plain
        page.warnings = [w for w in page.warnings if w["code"] != "partial"]  # it has now been read in full
        return page

    @staticmethod
    def parse(url, ctype, body, enc):
        if "html" in ctype or "xml" in ctype and "svg" not in ctype or re.match(rb"\s*<(?:!doctype html|html)", body[:200], re.I):
            return parse_html(body.decode(enc, "replace") if enc and _known(enc) else body, url)
        if ctype.startswith(("text/", "application/json")) or not ctype:
            return parse_text(body.decode("utf-8", "replace"), url)
        raise EngineError("unsupported", f"This kind of file is not supported ({ctype.split(';')[0][:60]}).")


def _known(enc):
    try:
        "".encode(enc)
        return True
    except LookupError:
        return False
