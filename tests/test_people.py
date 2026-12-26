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
