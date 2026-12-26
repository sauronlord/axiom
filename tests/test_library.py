"""Finding a company's own filing, Wikipedia's own table, and the exact row in either. All offline."""
import pytest

from engine.library import asked_period, encyclopedia, phrases, pick_filings, plain_name, which_company
from engine.page import parse_html
from engine.rank import get_slice, outline

NAMES = ["Acme Corp", "ACME BRICK HOLDINGS INC", "COSTA WHOLESALE CORP /NEW", "Zeta.com Inc", "The Walnut Co"]
KNOWN = {"names": {plain_name(n): i for i, n in enumerate(NAMES, 1)}, "tickers": {"IBX": 9}}


@pytest.mark.parametrize("q,cik", [
    ("Per Acme Corporation's FY2021 Form", 1), ("From Acme Brick Holdings, Inc.'s 2020 Form", 2), ("what were Costa Wholesale's total assets", 3),
    ("In Zeta.com's report", 4), ("From The Walnut Company's report", 5), ("On IBX's balance sheet", 9), ("what does an acme report say", None),
])
def test_the_company_a_question_names(q, cik):
    assert which_company(q, KNOWN) == cik


def test_the_period_a_question_asks_about():
    assert asked_period("From X's FY2019 Form 10-K as of February 2, 2019 and February 3, 2018") == ("2019-02-02", 2019)
    assert asked_period("In the 2021 annual report")[1] == 2021 and asked_period("fiscal 2023 total assets")[1] == 2023


def test_the_filing_for_that_period():
    rows = [("10-K", "2024-02-03", "n4", "d"), ("10-Q", "2023-10-28", "q", "d"), ("10-K", "2023-01-28", "n3", "c"), ("10-K", "2022-01-29", "n2", "b")]
    assert pick_filings(rows, "10-K", "2023-01-28", 2022) == [("2023-01-28", "n3", "c")]
    assert pick_filings(rows, "10-K", None, 2022)[0][1] == "n3"  # a fiscal 2022 that ends in January 2023
    assert pick_filings(rows, "10-K", None, None)[0][1] == "n4" and pick_filings(rows, "10-Q", None, 2023)[0][1] == "q"


def test_articles_a_question_may_mean():
    t = [x["title"] for x in encyclopedia("In the Oslo 1952 Winter Olympics overall medal table, how many are listed for Norway?")]
    assert t[0] == "1952 Winter Olympics medal table" and "Norway" in t
    assert "2001 Canadian census" in phrases("In the 2001 Canadian census table, what was it?") or encyclopedia("In the 2001 Canadian census table")[0]["title"] == "2001 Canadian census"
    assert {"Severn Bridge", "Forth Bridge"} <= {x["title"] for x in encyclopedia("Who designed the Severn Bridge, and when did the Forth Bridge open?")}


def filing():
    # Company filings give each figure three cells and draw the "$" in its own column.
    row = lambda name, a, b, money="": f'<tr><td colspan="3">{name}</td><td>{money}</td><td colspan="2">{a}</td><td></td><td>{money}</td><td colspan="2">{b}</td></tr>'
    fill = "".join(f"<p>Management discussed total results of operations in part {i}, and assets were reviewed.</p>" for i in range(60))
    return parse_html("<title>x-2022</title><body>" + fill + "<div>Note 5 Other assets</div><table>" + row("", 2022, 2021) + row("Total current assets", 4, 5, "$") + row("Deposits", 1, 2)
                      + "</table>" + fill + "<div>CONSOLIDATED BALANCE SHEETS</div><div>(in millions)</div><table>" + row("", 2022, 2021) + row("Cash", "1,000", "900", "$") + row("Inventories", "8,111", "6,222")
                      + row("Total current assets", "28,333", "26,444") + row("Total assets", "40,555", "37,666", "$") + "</table></body>", "https://x.org/f")


def test_a_filing_table_reads_cleanly_and_has_its_name():
    s = next(s for s in filing().slices if s.kind == "table" and "BALANCE" in s.title)
    assert "| Total assets | $40,555 | $37,666 |" in s.content and "| Inventories | 8,111 | 6,222 |" in s.content


def test_the_lines_asked_for_come_first_and_together():
    p = filing()
    s = get_slice(p, outline(p, "From the Consolidated Balance Sheets in X's FY2022 Form 10-K, give Inventories and Total current assets as of May 31, 2022.", 10)[0]["slice_id"]).content
    assert "8,111" in s and "28,333" in s


def test_the_row_wins_over_prose_about_the_table():
    rows = "".join(f"<tr><td>{i}</td><td>{c}</td><td>{40 - i}</td><td>{i}</td></tr>" for i, c in enumerate(["Uruguay", "Kenya", "Norway", "Chile"] + [f"Land {i}" for i in range(40)]))
    p = parse_html(f"<title>1952 Games medal table</title><h1>1952 Games medal table</h1><p>Uruguay led the medal table with 40 gold medals, the most in the overall medal table.</p><table><caption>1952 Games medal table</caption><tr><th>Rank</th><th>Nation</th><th>Gold</th><th>Total</th></tr>{rows}</table>", "https://x.org/m")
    q = "In the 1952 Games overall medal table, how many gold medals are listed for Kenya? Use the country row."
    s = get_slice(p, outline(p, q, 10)[0]["slice_id"]).content
    assert "| 1 | Kenya | 39 | 1 |" in s and "Land 9" not in s


def test_a_status_many_rows_share_does_not_pick_the_row():
    rows = "".join(f"<tr><td>3.{i}</td><td>{'end-of-life' if i < 10 else 'bugfix'}</td><td>20{i + 11}-10-05</td></tr>" for i in range(2, 15))
    p = parse_html(f"<title>Versions</title><h1>Status of versions</h1><table><tr><th>Branch</th><th>Status</th><th>End of life</th></tr>{rows}</table>", "https://x.org/v")
    s = get_slice(p, outline(p, "Zython 3.13 end of life", 10)[0]["slice_id"]).content
    assert "| 3.13 | bugfix | 2024-10-05 |" in s


def test_the_call_record_never_holds_sign_in_details(tmp_path, monkeypatch):
    import server
    from fastapi.testclient import TestClient
    log = tmp_path / "calls.log"
    monkeypatch.setattr(server, "CALLS", str(log))
    with TestClient(server.app, base_url="http://127.0.0.1") as c:
        c.post("/inspect", json={"contract": "agent-search/1", "url": "http://127.0.0.1:1/x", "query": "q", "account": {"username": "u", "password": "hush"}})
    assert "/inspect" in log.read_text() and "hush" not in log.read_text()


CALENDAR = [{"name": "3.2", "releaseDate": "2026-01-10", "isLts": False, "ltsFrom": None}, {"name": "3.1", "releaseDate": "2025-02-10", "isLts": True, "ltsFrom": None}, {"name": "3.0", "releaseDate": "2024-03-10", "isLts": False, "ltsFrom": None}, {"name": "2.9", "releaseDate": "2023-03-10", "isLts": True, "ltsFrom": None}]


@pytest.mark.parametrize("q,want", [
    ("As of June 1, 2025, when did the two newest Zed versions first ship?", ["3.1", "3.0"]),
    ("As of June 1, 2024, what is the newest Zed LTS version?", ["2.9"]),
    ("When was Zed 3.0 released?", ["3.0"]),
    ("As of March 2, 2025, the newest Zed version", ["3.1"]),
    ("As of 1 June 2024, the newest Zed 2.x version", ["2.9"]),
])
def test_the_releases_a_question_means(q, want):
    from engine.library import as_of, pick_releases
    assert [r[0] for r in pick_releases(CALENDAR, q, as_of(q))] == want


def test_a_product_is_named_with_a_capital():
    from engine.library import which_product, written
    slugs = {"nodejs", "go", "ruby-on-rails", "ruby"}
    assert which_product("When did Node.js 22 ship?", slugs)[0] == "nodejs" and which_product("newest Ruby on Rails version", slugs)[0] == "ruby-on-rails"
    assert which_product("Where did the latest release go?", slugs) is None
    assert all(written("2024-10-07").search(x) for x in ["Oct. 7, 2024", "7 October 2024", "October 7th, 2024", "2024-10-07"]) and not written("2024-10-07").search("October 17, 2024")


def test_a_release_page_leads_with_its_date():
    fill = "".join(f"<p>The two newest versions first ship with stable feature number {i} on many dates.</p>" for i in range(20))
    p = parse_html(f"<title>Zed v3.1</title><h1>Zed v3.1</h1><p>Zed 3.1 rc 2 was published on February 1, 2025.</p><p>By the Release Team | Monday, February 10, 2025</p>{fill}<p>Version 3.2 was released on January 10, 2026.</p>", "https://x.org/r")
    s = get_slice(p, outline(p, "As of June 1, 2025, on what dates did the two newest Zed versions first ship?", 10)[0]["slice_id"]).content
    assert "February 10, 2025" in s


def test_a_broken_link_does_not_lose_the_page():
    p = parse_html('<title>T</title><p>The bridge is 354 m long.</p><a href="http://[broken">x</a><a href="/ok">ok</a>', "https://x.org/r")
    assert "354 m" in p.text and [u for u, _ in p.links] == ["https://x.org/ok"]


def test_a_release_becomes_long_term_later():
    from engine.library import pick_releases
    rows = [{"name": "24", "releaseDate": "2025-05-06", "isLts": True, "ltsFrom": "2025-10-28"}, {"name": "22", "releaseDate": "2024-04-24", "isLts": True, "ltsFrom": "2024-10-29"}]
    assert [r[0] for r in pick_releases(rows, "newest Zed LTS version", "2025-06-01")] == ["22"]


def test_the_makers_site_and_a_search_within_it():
    from engine.library import makers_site
    from engine.search import one_site
    p = {"links": {"releasePolicy": "https://github.com/zed/zed"}, "releases": [{"latest": {"link": "https://www.zed.dev/releases/3"}}]}
    assert makers_site(p) == "zed.dev" and one_site("Zed 3 released site:zed.dev") == ("Zed 3 released", "zed.dev") and one_site("what is site:x") == ("what is site:x", None)


def test_a_see_through_background_hides_nothing():
    p = parse_html('<p style="background-color:rgba(0,0,0,0);color:rgba(0,0,0,1)">Goodwill was 512 million.</p><p style="color:rgba(9,9,9,0)">Ghost words here.</p><p style="color:rgb(0,0,0);background:rgb(0,0,0)">Black on black.</p>', "https://x.org/g")
    assert "512 million" in p.text and "Ghost" not in p.text and "Black" not in p.text


def test_the_list_of_exhibits_does_not_answer_a_question_about_the_accounts():
    row = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
    ex = "".join(row(f"10.{i}", f"Acme Corporation 20{i:02d} Deferral Plan for Outside Directors, effective December 31, 2022", "10-K", "2022") for i in range(8, 20))
    p = parse_html(f"<title>acme-2022</title><table>{ex}</table><table>{row('', 'Dec 31, 2022', 'Dec 25, 2021')}{''.join(row(f'Line {i} of the statement', i, i + 1) for i in range(12))}{row('Total current assets', '50,777', '58,333')}</table>", "https://x.org/i")
    assert "50,777" in get_slice(p, outline(p, "From Acme Corporation's FY2022 Form 10-K, what were total current assets as of December 31, 2022?", 10)[0]["slice_id"]).content


def test_the_company_archive_is_asked_again_after_one_refusal():
    import asyncio
    import httpx
    import pytest
    from engine.library import polite

    class Busy:
        def __init__(self, *codes): self.codes = list(codes)
        async def get(self, url, **k): return httpx.Response(self.codes.pop(0), request=httpx.Request("GET", url))
    assert asyncio.run(polite(Busy(403, 200), "https://www.sec.gov/x")).status_code == 200
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(polite(Busy(403, 403, 200), "https://www.sec.gov/x"))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(polite(Busy(403, 200), "https://other.example/x"))
