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
