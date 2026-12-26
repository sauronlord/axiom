"""A release's own page before the maker's list of releases, and every sentence that says from which version something holds."""
import asyncio

import pytest

from engine import search
from engine.facts import release_rows
from engine.page import parse_html
from engine.rank import get_slice, outline

ROWS = [("2026-10-09", "3.54.0"), ("2025-06-06", "3.50.1"), ("2025-05-29", "3.50.0"), ("2025-02-18", "3.49.1"), ("2025-02-06", "3.49.0"), ("2025-01-14", "3.48.0")]
LIST = parse_html("<html><head><title>History Of Quill Releases</title></head><body><h1>History Of Quill Releases</h1><table><tr><th>Date</th><th>Version</th></tr>"
                  + "".join(f'<tr><td>{d}</td><td><a href="/releaselog/{v.replace(".", "_")}.html">{v}</a></td></tr>' for d, v in ROWS) + "</table></body></html>", "https://quill.test/chronology.html")
NEWEST = "newest Quill 3.x minor series initial release as of June 1 2025 official Quill release log"


@pytest.mark.parametrize("query, link", [(NEWEST, "3_50_0"), ("previous to " + NEWEST, "3_49_0")])
def test_the_row_of_a_release_leads_to_its_own_page(query, link):
    rows = release_rows(LIST, query)
    assert len(rows) == 1 and search.page_of_row(LIST, rows[0]) == f"https://quill.test/releaselog/{link}.html"


def test_a_download_or_another_site_is_not_the_page_of_a_release():
    p = parse_html('<html><body><table><tr><th>Date</th><th>Version</th></tr>' + "".join(f"<tr><td>{d}</td><td>{v}</td></tr>" for d, v in ROWS)
                   + '</table><a href="/quill-3.50.0.zip">3.50.0</a><a href="https://other.test/3_50_0.html">3.50.0</a></body></html>', "https://quill.test/chronology.html")
    assert search.page_of_row(p, release_rows(p, NEWEST)[0]) is None


@pytest.mark.parametrize("works", [True, False])
def test_find_puts_the_release_page_first_and_the_list_second(monkeypatch, works):
    note = parse_html("<html><head><title>Quill Release 3.50.0 On 2025-05-29</title></head><body><h1>Quill Release 3.50.0 On 2025-05-29</h1><p>Adds a timeout for locks that block, and a faster planner.</p></body></html>",
                      "https://quill.test/releaselog/3_50_0.html")

    async def read_all(fetcher, hits, *_, **__):
        for h in hits:
            if h["url"] == LIST.url:
                h["page"] = LIST
            elif h["url"] == note.url and works:
                h["page"] = note
            else:
                h["error"] = "not_found"

    async def web(client, query, days, *_, **__):
        return [{"url": LIST.url, "title": LIST.title, "snippet": "", "history": True}]

    async def nothing(*_, **__):
        return []
    monkeypatch.setattr(search, "read_all", read_all)
    monkeypatch.setattr(search, "web_search", web)
    for name in ("laureates", "titled", "filings", "announcements", "first_hand"):
        monkeypatch.setattr(search, name, nothing)

    class Fetcher:
        client = None
    got = [r["url"] for r in asyncio.run(search.find(Fetcher(), NEWEST))]
    assert got == ([note.url, LIST.url] if works else [LIST.url])


FILL = "".join(f"<p>Plain words of paragraph {i} say how the tool treats collections in day to day work and nothing else.</p>" for i in range(30))
RULES = ("<html><head><title>Quill rule 12</title></head><body><h1>Quill rule 12</h1><h2>Compatibility</h2><p>Generic collections in notes need the reader version 2.7 of Quill. Generic collections are read by the Quill reader.</p>" + FILL
         + "<h2>Details</h2><p>Starting with Quill 2.9, the following built-in collections become generic at runtime:</p><ul>" + "".join(f"<li>{w}</li>" for w in ("list", "tuple", "map", "set", "queue", "stack", "chain", "table", "heap", "ring")) + "</ul></body></html>")


def test_a_version_question_gets_every_sentence_that_names_one():
    p = parse_html(RULES, "https://quill.test/12")
    first = lambda q: get_slice(p, outline(p, q, 5)[0]["slice_id"]).content
    assert "Starting with Quill 2.9" in first("Quill generic collections in notes reader version")
    assert "Starting with Quill 2.9" not in first("Quill generic collections in notes reader compatibility")


def test_the_announcement_made_on_the_day_goes_before_release_notes_and_their_copies(monkeypatch):
    body = "".join(f"<p>Quill notes line {i} tell in plain words what has changed for those who use the tool.</p>" for i in range(12))
    notes = lambda v: parse_html(f"<title>Quill 4.2 release notes</title><h1>Quill 4.2 release notes</h1><p>April 3, 2023</p>{body}", f"https://docs.quill.test/en/{v}/releases/4.2/")
    news = parse_html("<title>Quill 4.2 released</title><h1>Quill 4.2 released</h1><p>Posted on April 3, 2023. Quill 4.2 is a long-term support release.</p>", "https://quill.test/weblog/2023/apr/03/quill-42/")
    pages = {p.url: p for p in (notes("5.1"), notes("6.1"), news)}

    async def read_all(fetcher, hits, *_, **__):
        for h in hits:
            h.update({"page": pages[h["url"]]} if h["url"] in pages else {"error": "not_found"})

    async def told(client, query):
        return [{"url": u, "title": p.title, "snippet": "", "release": ("4.2", "2023-04-03")} for u, p in pages.items()]

    async def nothing(*_, **__):
        return []
    monkeypatch.setattr(search, "read_all", read_all)
    monkeypatch.setattr(search, "announcements", told)
    monkeypatch.setattr(search, "web_search", nothing)
    for name in ("laureates", "titled", "filings", "first_hand"):
        monkeypatch.setattr(search, name, nothing)

    class Fetcher:
        client = None
    got = asyncio.run(search.find(Fetcher(), "previous to latest LTS series of Quill as of December 31, 2025 official release notes"))
    assert got[0]["url"] == news.url and got[0]["date"] == "2023-04-03"
    assert sum("/releases/4.2" in r["url"] for r in got) == 1


def test_an_issue_written_on_the_day_is_no_announcement():
    day = "2025-02-11"
    assert search.on_the_day("https://github.com/quill/quill/issues/71", day, day, "February 11, 2025") == 0
    assert search.on_the_day("https://quill.test/blog/quill1.24", None, day, "Ada Orr, for the Quill team\n11 February 2025\nToday we release Quill 1.24") == 1
    assert search.on_the_day("https://quill.test/news/x", "2025-02-12", day) == 2 and search.on_the_day("https://quill.test/2025/02/11/x", None, day) == 2


def test_official_sites_are_found_when_wikipedia_turns_us_away():
    import httpx
    import engine.library as lib
    asked = []

    async def answer(client, url, **k):
        asked.append(url)
        if "wikipedia" in url:
            raise httpx.HTTPError("too many requests")
        claim = {"P856": [{"rank": "normal", "mainsnak": {"datavalue": {"value": "https://www.orrmuseum.test/visit"}}}]}
        data = {"entities": {"Q5": {"sitelinks": {"enwiki": {"title": "Orr Museum"}}, "claims": claim}, "-1": {"missing": ""}}}
        return type("Reply", (), {"json": lambda self: data})()
    old, lib.polite = lib.polite, answer
    try:
        assert asyncio.run(lib.own_sites(None, "Orr Museum opening hours")) == ["orrmuseum.test"]
        assert asyncio.run(lib.own_sites(None, "Quxley Tower ZQX")) == [] and any("wikipedia" in u for u in asked)
        lib.OWN.clear()
        assert asyncio.run(lib.own_sites(None, "Tower of Quxley Orr Museum")) == ["orrmuseum.test"]  # two names run together
    finally:
        lib.polite = old
        lib.OWN.clear()


def test_a_service_that_turns_us_away_is_left_alone_for_a_while():
    import httpx
    from engine import library as lib
    calls = []

    class Busy:
        async def get(self, url, **k):
            calls.append(url)
            return httpx.Response(429, request=httpx.Request("GET", url))
    try:
        for _ in range(3):
            with pytest.raises(httpx.HTTPError):
                asyncio.run(lib.polite(Busy(), "https://lookup.test/api", tries=1))
        assert len(calls) == 1
        assert asyncio.run(lib.own_sites(Busy(), "Orr Museum opening hours", tries=1)) == []
    finally:
        lib.RESTING.clear()
        lib.OWN.clear()


def test_the_body_in_charge_is_not_taken_for_the_subject():
    from engine.facts import key_lines
    from engine.rank import units
    p = parse_html("<title>Orr Tower - Wiki</title><h1>Orr Tower</h1><p>Orr Tower is a stone tower on Quill Island, kept by the National Heritage Office of the island for the many people who come.</p>"
                   "<h2>History</h2><p>It was dedicated on October 28, 1886, before a large crowd.</p><h2>Management</h2><p>The National Heritage Office took it over in 1933 and repaired it.</p>", "https://w.test/wiki/Orr_Tower")
    lines = [units(s)[1][i] for s, i in key_lines(p, "Orr Tower dedication year National Heritage Office history")]
    assert any("October 28, 1886" in x for x in lines)


def test_announcements_of_two_releases_are_no_copies():
    same = "".join(f"<p>Paragraph {n} about how the community of Quill makes its releases, word for word the same each time it is printed.</p>" for n in range(12))
    page = lambda v: parse_html(f"<title>Quill {v}</title><h1>Quill {v}</h1><p>Quill {v} is here.</p>{same}", f"https://quill.test/{v}")
    row = lambda v, r: (1, {"page": page(v), "url": f"https://quill.test/{v}", "release": r}, {})
    two = [row("1.32", ("1.32", "2024-12-11")), row("1.31", ("1.31", "2024-08-13"))]
    assert len(search.telling(two, "two newest Quill releases")) == 2
    assert len(search.telling([two[0], row("1.32", ("1.32", "2024-12-11"))], "two newest Quill releases")) == 1


def test_a_particular_question_is_not_answered_by_the_article_on_the_country():
    page = parse_html("<title>x</title><p>y</p>", "https://a.test/")
    land = {"title": "United Quillia", "name": "United Quillia - Wiki", "reference": 1.2, "page": page}
    wage = {"title": "Minimum wage", "name": "Minimum wage | Quillia Labour Office", "page": page}
    assert search.too_broad(land, "federal minimum wage United Quillia", [land, wage])
    assert not search.too_broad(land, "federal minimum wage United Quillia", [land])
    assert not search.too_broad(land, "United Quillia opening year", [land, wage]) and not search.too_broad(land, "United Quillia capital", [land, wage])


def test_opening_hours_are_no_opening_year():
    from engine.facts import asked_kinds
    assert not asked_kinds("what time does the Quill Exchange open") and not asked_kinds("Quill Museum opening hours")
    assert [k[0] for k in asked_kinds("Quill Museum opening year")] == ["open"]


def test_an_ordinary_page_that_says_no_counts_as_refused():
    from engine.fetch import REFUSAL
    assert REFUSAL.search("Access Denied\nYou don't have permission to access this server.") and REFUSAL.search("Just a moment...")
    assert not REFUSAL.search("How to grant access\nUsers who were denied access can ask an administrator.")
