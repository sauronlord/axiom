"""Who a question describes, prize records, and names written another way."""
import pytest

from engine.facts import asks_about_someone, someone
from engine.page import parse_html
from engine.prizes import pick
from engine.rank import missing_names
from engine.works import issued


def page(title, text):
    return parse_html(f"<title>{title}</title><h1>{title}</h1><p>{text}</p>", "https://a.example/" + title.replace(" ", "_"))


@pytest.mark.parametrize("query,text,who", [
    ("birth year of the explorer the Lode River is named after", "The Lode River was named after Scotsman Alan Lode Carrick in 1802.", "Alan Lode Carrick"),
    ("birth year of the astronomer the Kell Probe is named for", "The Kell Probe is named after Dr. Kell. It was named for Ines Kell, who predicted the wind.", "Ines Kell"),
    ("birth year of the founder of the Red Lantern Society", "The Red Lantern Society was founded by Ida Marsh in 1871.", "Ida Marsh"),
    ("year of birth of the designer of the Orrin Bridge", "The Orrin Bridge was designed by Sir Hugh Vane.", "Hugh Vane")])
def test_the_person_a_page_names(query, text, who):
    assert someone([page(query.split(" the ")[-1].split(" is ")[0], text)], query, asks_about_someone(query)) == who


ROWS = [("peace", 1970, "Nils Berg", "u1", ("Nils Berg", "Oslo Norway", "for the green revolution in farming", "man")),
        ("peace", 2004, "Wanja Muta", "u2", ("Wanja Muta", "Nyeri Kenya", "for her contribution to sustainable development", "woman"))]


def test_part_of_an_organisations_name_is_not_a_match():
    assert [r[2] for r in pick(ROWS, "Nobel Peace Prize laureate founder of the Green Belt Movement Kenya prize year")] == ["Wanja Muta"]


def test_greek_letters_are_read_by_name():
    assert not missing_names(page("Optimizer", "Good settings are α = 0.001 and β1 = 0.9."), "Optimizer default settings alpha beta1")


@pytest.mark.parametrize("query,out", [
    ("NIST SP 800-63B minimum length", ("800-63b", "nist.gov")), ("FIPS 197 rounds", ("197", "nist.gov")),
    ("Regulation (EU) 2016/679 article 17", ("2016/679", "eur-lex.europa.eu")), ("best phone under 500", None)])
def test_who_issues_a_numbered_document(query, out):
    assert issued(query) == out


def test_rows_of_a_short_register_come_with_the_ones_that_change_them():
    from engine.rank import get_slice, outline
    rows = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in [
        ("12/K", "2025-03-01", "Bakery stall fee: 40 crowns"), ("19/K", "2025-07-01", "Bakery stall fee: 55 crowns"),
        ("23/K", "2025-08-02", "Ordinance 19/K is suspended"), ("31/K", "2027-08-02", "Bakery stall fee: 60 crowns")])
    p = parse_html(f"<html><head><title>Register | Orl Town</title></head><body><header>Orl Town</header><main><h1>Register of fees</h1><table><tr><th>No</th><th>Effect</th><th>Summary</th></tr>{rows}</table>"
                   "<p>A suspended ordinance has no effect until the suspension is lifted by the council.</p></main><footer>Orl Town</footer></body></html>", "https://orl.example/register")
    for q in ("Orl Town bakery stall fee", "Orl Town register of fees"):
        first = get_slice(p, outline(p, q, 3)[0]["slice_id"])
        assert "19/K is suspended" in first.content and "has no effect" in first.content or "register" in q and first.kind == "table", (q, first)
        assert "Orl Town" not in first.content


def test_a_page_without_a_body_tag_is_read():
    p = parse_html("<!doctype html><title>Fees</title><header>Orl Town</header><main><h1>Fees</h1><p>The stall fee is 55 crowns.</p></main>", "https://orl.example/fees")
    assert any("55 crowns" in s.content for s in p.slices)


def test_the_next_holder_of_a_record_does_not_replace_the_page():
    row = "<table><tr><td>Longest span</td></tr><tr><td>Preceded by<br>Orr Bridge</td><td>Vane Bridge 1937-1964</td><td>Superseded by <a href='/kell'>Kell Bridge</a></td></tr></table>"
    p = parse_html(f"<title>Vane Bridge</title><h1>Vane Bridge</h1><p>Vane Bridge opened in 1937.</p>{row}", "https://a.example/vane")
    assert not p.superseded_by and not p.warnings


def test_a_company_is_known_by_the_one_word_people_use():
    from engine.library import which_company
    known = {"names": {("cisco", "systems"): 1, ("boston", "scientific"): 2}, "tickers": {}, "words": {"cisco": 1, "boston": 2}}
    assert which_company("Cisco fiscal 2021 goodwill", known, True) == 1
    assert not which_company("City of Boston annual report 2021", known)


def test_a_city_is_not_the_company_called_city():
    from engine.library import which_company
    assert not which_company("City of Boston annual report", {"names": {("city",): 7}, "tickers": {}})


def test_a_heading_row_brings_the_figures_below_it():
    from engine.rank import get_slice, outline
    rows = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in [("Assets", ""), ("Cash", "8,096"), ("Stock on hand", "5,953"), ("Land and buildings", "19,279"), ("Patents bought", "22,933"), ("Other items", "10,000"), ("", "$66,261"), ("Liabilities", ""), ("Loans", "2,412"), ("Trade payables", "4,609")])
    p = parse_html(f"<title>Orr annual report</title><h1>Orr annual report</h1><h2>Balance sheet</h2><table><tr><th>December 31</th><th>2021</th></tr>{rows}</table><p>{'The notes are part of these accounts. ' * 30}</p>", "https://a.example/orr")
    q = "Orr 2021 Form 10-K consolidated balance sheet total assets"
    assert "66,261" in get_slice(p, outline(p, q, 3)[0]["slice_id"]).content


def test_public_services_are_asked_again_after_a_refusal():
    import asyncio
    import httpx
    from engine.library import polite
    seen = []

    def reply(r):
        seen.append(r.url.host)
        return httpx.Response(429 if len(seen) == 1 else 200, json={"ok": 1}, headers={"retry-after": "1"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            return (await polite(c, "https://data.sec.gov/x")).json(), (await polite(c, "https://en.wikipedia.org/x")).json()
    assert asyncio.run(go()) == ({"ok": 1}, {"ok": 1}) and len(seen) == 3


def test_every_part_offered_can_be_opened():
    from engine.rank import get_slice, outline, role_view
    rows = "".join(f"<tr><td>Rate limit {chr(65 + i % 26)}{i}</td><td>{i * 7} requests</td></tr>" for i in range(150))
    p = parse_html(f"<title>Orr limits</title><h1>Orr limits</h1><table><tr><th>Limit</th><th>Maximum</th></tr>{rows}</table><p>Limits can be raised on request.</p>", "https://orr.example/limits")
    for role in ("engineering", "finance", "security"):
        for o in outline(p, role_view("Orr launch review", role), 5):
            assert get_slice(p, o["slice_id"]), o["slice_id"]


def test_one_page_under_several_addresses_is_listed_once():
    from engine.search import dedupe, one_page
    urls = ["https://d.example/limits/", "https://d.example/limits/index.md", "https://d.example/en/limits.md", "https://d.example/en_eu/limits.html"]
    assert len({one_page(u) for u in urls}) == 1 and one_page("https://d.example/prices") != one_page(urls[0])
    assert [h["url"] for h in dedupe([{"url": "https://someone@d.example/x"}, {"url": urls[0]}])] == [urls[0]]



def test_a_bare_row_comes_with_the_sentence_that_says_who_it_is_about():
    from engine.rank import get_slice, outline
    p = parse_html("<title>Ida Vane - Reference</title><h1>Ida Vane</h1><table><tr><th colspan=2>Ida Vane</th></tr><tr><td>Born</td><td>12 June 1806, Orrstad</td></tr><tr><td>Occupation</td><td>Engineer</td></tr><tr><td>Known for</td><td>Bridges</td></tr><tr><td>Height</td><td>170 cm</td></tr></table>"
                   "<p>Ida Vane was an engineer who designed the Kell Bridge. She worked for forty years in the north of the country.</p>" + "<p>Later work covered ports, canals and roads in many places.</p>" * 12, "https://r.example/vane")
    said = get_slice(p, outline(p, "Ida Vane date of birth", 1)[0]["slice_id"]).content
    assert "12 June 1806" in said and "was an engineer who designed" in said


def test_the_paper_several_pages_cite_is_found():
    from engine.search import cited_paper
    page = lambda n, body: {"url": f"https://p{n}.example/post", "page": parse_html(f"<title>Post</title><p>About a model.</p>{body}", f"https://p{n}.example/post")}
    refs = "".join(f"<a href='https://arxiv.org/abs/1801.0{i:04d}'>ref</a> " for i in range(20))
    hits = [page(1, refs + "<a href='https://arxiv.org/abs/1706.03762'>paper</a>"), page(2, "<p>arXiv:1706.03762</p>"), page(3, "<p>No source.</p>")]
    assert cited_paper(hits) == "https://arxiv.org/pdf/1706.03762"
    assert cited_paper(hits[2:]) is None and cited_paper([hits[0]]) is None


def test_an_abbreviated_body_leads_to_its_own_site():
    import asyncio
    import engine.library as lib

    class Reply:
        def __init__(self, data): self.data = data
        def json(self): return self.data

    async def answer(client, url, **k):
        if "wikipedia" in url:
            return Reply({"query": {"redirects": [{"from": "ZQXA", "to": "Zeta Quality Authority"}], "pages": [{"title": "Zeta Quality Authority", "pageprops": {"wikibase_item": "Q9"}}]}})
        return Reply({"entities": {"Q9": {"claims": {"P856": [{"rank": "normal", "mainsnak": {"datavalue": {"value": "https://www.zqa.example/"}}}]}}}})
    old, lib.polite = lib.polite, answer
    try:
        assert asyncio.run(lib.own_sites(None, "ZQXA registry of codes")) == ["zqa.example"]
    finally:
        lib.polite = old
        lib.OWN.clear()


def test_a_readable_page_stands_for_its_raw_twin():
    from engine.search import dedupe
    urls = ["https://d.example/codes/codes.xml", "http://www.d.example/codes/codes.xhtml", "https://d.example/other.txt"]
    assert [h["url"] for h in dedupe([{"url": u} for u in urls])] == urls[1:]


def test_who_designed_it_gives_one_row_and_not_the_whole_box():
    rows = "".join(f"<tr><th>{a}</th><td>{b}</td></tr>" for a, b in [("Crosses", "River Orr"), ("Design", "Suspension bridge"), ("Total length", "400 m"), ("Designer", "Ada Quill"), ("Opened", "4 May 1901"), ("Toll", "Free"), *((f"Span {i}", f"{i * 11} m") for i in range(14))])
    page = parse_html(f"<title>Orr Bridge - Site</title><h1>Orr Bridge</h1><table>{rows}</table><p>Orr Bridge is a road bridge across the River Orr, close to the old town.</p>", "https://x.example/orr")
    from engine.rank import get_slice, outline
    text = get_slice(page, outline(page, "Orr Bridge original designer", 1)[0]["slice_id"]).content
    assert "| Designer | Ada Quill |" in text and "Suspension bridge |" not in text and "Span 9" not in text and "is a road bridge" in text


def test_a_namesake_shares_the_name_of_the_thing():
    from engine.facts import someone, which_thing
    p = parse_html("<title>Quarrow River</title><h1>Quarrow River</h1><p>The Quarrow River is the longest river in Orland. It is the longest river in Orland by far.</p>"
                   "<p>Hume reached it in 1830 and named it the Quarrow River in honour of the then British Secretary of State for War, Sir George Quarrow, and went on.</p>"
                   "<h2>Towns</h2><p>One town by the river has a Jane Street, named in honour of Jane Carlow, the wife of the longest serving man of the river.</p>", "https://x.test/quarrow")
    q = "birth year of the man the longest river in Orland is named after"
    assert which_thing([p.text], q) == "Quarrow River"
    assert someone([p], q, "name", "Quarrow River") == someone([p], q, "name") == "George Quarrow"
