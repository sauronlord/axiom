"""Reads pages that only fill in inside a browser. Slow, so it is the last resort."""
import asyncio
import time
from urllib.parse import urljoin, urlsplit

from .fetch import EngineError, check_url

SKIP = {"image", "media", "font", "manifest", "texttrack", "eventsource", "other"}
# Outside stylesheets can hide text, so copy what the browser computed onto the page itself.
MARK = """() => { for (const e of document.body.querySelectorAll('*')) {
  const c = getComputedStyle(e), p = [];
  if (c.display === 'none') p.push('display:none');
  if (c.visibility === 'hidden') p.push('visibility:hidden');
  if (c.opacity === '0') p.push('opacity:0');
  if (parseFloat(c.fontSize) === 0) p.push('font-size:0');
  if (parseFloat(c.textIndent) < -500) p.push('text-indent:-9999px');
  if (c.position !== 'static' && (parseFloat(c.left) < -500 || parseFloat(c.top) < -500)) p.push('left:-9999px');
  if (p.length) e.setAttribute('style', (e.getAttribute('style') || '') + ';' + p.join(';'));
} return document.documentElement.outerHTML }"""


class Browser:
    def __init__(self):
        self.pw = self.chrome = None
        self.lock, self.slots = asyncio.Lock(), asyncio.Semaphore(3)

    async def start(self):
        async with self.lock:
            if not (self.chrome and self.chrome.is_connected()):
                from playwright.async_api import async_playwright
                if not self.pw:
                    self.pw = await async_playwright().start()
                self.chrome = await self.pw.chromium.launch(chromium_sandbox=True)  # these pages are untrusted
        return self.chrome

    async def close(self):
        if self.chrome:
            await self.chrome.close()
        if self.pw:
            await self.pw.stop()

    @staticmethod
    async def guard(route):
        """Lets a request out only after checking its address and every redirect it takes."""
        req = route.request
        try:
            if req.resource_type in SKIP:
                return await route.abort()
            url, kw = req.url, {}
            for _ in range(6):
                await check_url(url)
                r = await route.fetch(url=url, max_redirects=0, timeout=6000, **kw)
                if r.status not in (301, 302, 303, 307, 308) or not r.headers.get("location"):
                    return await route.fulfill(response=r)
                nxt = urljoin(url, r.headers["location"])
                if urlsplit(nxt).netloc != urlsplit(url).netloc:
                    # Sign-in details stay with the site they were given for.
                    kw["headers"] = {k: v for k, v in req.headers.items() if k.lower() not in ("cookie", "authorization")}
                if r.status in (301, 302, 303) and req.method != "GET":
                    kw.update(method="GET", post_data="")
                url = nxt
            await route.abort()
        except EngineError:
            await route.abort("blockedbyclient")
        except Exception:
            try:
                await route.abort()
            except Exception:
                pass  # the page has already closed

    async def render(self, url, cookies, seconds, agent):
        """Returns the page's HTML once its text has stopped changing."""
        end = time.monotonic() + seconds
        async with self.slots:
            chrome = await self.start()
            ctx = await chrome.new_context(user_agent=agent, service_workers="block", accept_downloads=False)
            try:
                if cookies:
                    await ctx.add_cookies([{"name": k, "value": v, "url": url} for k, v in cookies.items()])
                await ctx.route("**/*", self.guard)
                await ctx.route_web_socket("**/*", lambda ws: ws.close())
                page = await ctx.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=max(1, end - time.monotonic()) * 1000)
                last, still = -1, 0
                while time.monotonic() < end - .5:
                    n = await page.evaluate("document.body ? document.body.innerText.length : 0")
                    still = still + 1 if n == last else 0
                    last = n
                    # Settled: a full page needs a short pause, a near-empty one a longer wait.
                    if still >= (3 if n > 200 else 8 if n > 60 else 16):
                        break
                    await asyncio.sleep(.25)
                return page.url, await page.evaluate(MARK)
            finally:
                try:
                    await asyncio.wait_for(ctx.close(), 5)
                except Exception:
                    if self.chrome is chrome:
                        self.chrome = None  # it has hung, so the next page gets a new one
                        asyncio.ensure_future(chrome.close()).add_done_callback(lambda t: t.cancelled() or t.exception())
