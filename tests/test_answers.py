"""Questions people type: the winner of a table, answers of the right kind, and no answer rather than a wrong one."""
import pytest

from engine.answer import Question, facts, private, read_page
from engine.extreme import amount, asked, extreme
from engine.page import parse_html
from engine.rank import words

STATES = """<title>Provinces of Zor</title><h1>Provinces of Zor</h1><p>Four areas were provinces whose status mostly remained unchanged:</p>
<h2>Provinces</h2><table><tr><th>Province</th><th>Region</th><th>Capital</th><th>Population</th><th>Area (km2)</th></tr>
<tr><td>Total</td><td>Zor</td><td>Mid</td><td>12,00,900</td><td>99,000</td></tr>
<tr><td>Ama</td><td>North</td><td>Aton</td><td>3,00,000</td><td>9,000</td></tr>
<tr><td>Bel</td><td>South</td><td>Beton</td><td>9,00,000 [4]</td><td>700</td></tr>
<tr><td>Cor</td><td>North</td><td>Cton</td><td>800</td><td>80,000</td></tr>
<tr><td>Dun</td><td>South</td><td>Dton</td><td>100</td><td>9,300</td></tr></table>
<p>Memorial Hall was built for Queen Ada Vane. Critics praised it.</p><p>The first bridge in Zor opened early.</p>"""


def page(html):
    return parse_html(html, "https://a.org/zor")


@pytest.mark.parametrize("query,name", [
    ("which province has the most population", "Bel"), ("which province has the least population", "Dun"), ("largest province by area", "Cor"), ("smallest province by area", "Bel"),
    ("second most populous province", "Ama"), ("which province in the north has the highest population", "Ama")])
def test_the_winner_of_a_table_is_worked_out(query, name):
    got = read_page(page(STATES), query)
    assert got["sure"] and got["name"] == name and got["line"].startswith(f"| {name} |") and "rows by" in got["note"]


@pytest.mark.parametrize("query", ["which province has the most airports", "tallest volcano", "who built memorial hall", "how tall is memorial hall", "price of memorial hall ticket", "when did the first bridge open", "what is my wifi password"])
def test_no_answer_rather_than_a_wrong_one(query):
    got = read_page(page(STATES), query)
    assert got is None or not got["sure"], got["line"]


def test_names_may_run_along_the_top_of_a_table():
    t = "<title>Moons</title><table><tr><th>Planet</th><th>Ax</th><th>Bo</th><th>Cy</th><th>Di</th></tr><tr><td>Number of moons</td><td>2</td><td>115</td><td>293</td><td>0</td></tr></table>"
    assert extreme(page(t), "which planet has the most moons")["name"] == "Cy"


@pytest.mark.parametrize("cell,n", [("1.4 billion", 1.4e9), ("12,34,567 [3]", 1234567), ("$5m", 5e6), ("5 m", 5), ("2 crore", 2e7), ("−3 °C", -3), ("n/a", None)])
def test_numbers_as_tables_write_them(cell, n):
    assert amount(cell) == n


def test_only_comparisons_are_treated_as_comparisons():
    assert asked("tallest building in the world") and asked("cheapest plan")
    assert not any(map(asked, ["what is the maximum upload size", "at most how many", "how tall is the highest tower"]))


def test_kinds_and_words():
    assert [Question(q).kind for q in ("who is the ceo of google", "when was it built", "capital of france", "how many days in a year", "what is gravity", "why is the sky blue", "how to bake a cake")] == ["person", "date", "place", "number", "meaning", "reason", "way"]
    assert words("lakes pages cities") == words("lake page city")
    assert "china" not in facts("name", "India overtook China in 2023.", "most populous country")
    assert private("what is my pin") and not private("what is my ip address")


def test_an_agent_gets_the_winning_row_first():
    from engine.rank import get_slice, outline
    p = page(STATES)
    first = outline(p, "which province has the most population", 5)[0]
    assert first["title"].startswith("Bel. Highest of 4 rows") and "| Bel |" in get_slice(p, first["slice_id"]).content
    assert not outline(p, "capital of Ama", 5)[0]["title"].startswith("Ama. Highest")
