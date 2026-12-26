"""The first part offered must hold every fact, because an agent often opens nothing else."""
from engine.page import parse_html as read_html
from engine.rank import get_slice, outline
from engine.prizes import pick
from engine.library import written

FILL = "Plain words about nothing in particular fill this space so that the part is long enough to be cut. " * 6


def page(body, title="Doc"):
    return read_html(f"<html><head><title>{title}</title></head><body>{body}</body></html>", "https://x.test/a")


def first(p, q):
    o = outline(p, q, 6)[0]
    return get_slice(p, o["slice_id"]).content


def test_two_sections_that_answer_together_come_as_one_part():
    p = page(f"<h2>Frame size</h2><p>{FILL} The MAX_FRAME setting may be between 16384 and 16777215 octets. {FILL}</p>"
             f"<h2>MAX_FRAME</h2><p>{FILL} Any other value of the MAX_FRAME setting is a connection error of type PROTOCOL_ERROR. {FILL}</p>")
    s = first(p, "MAX_FRAME setting allowed value and connection error")
    assert "16777215" in s and "PROTOCOL_ERROR" in s and "[...]" in s


def test_a_joined_part_opens_again_and_a_wrong_one_does_not():
    p = page(f"<h2>One</h2><p>{FILL} The pump limit is 40 bar. {FILL}</p><h2>Two</h2><p>{FILL} The pump limit rises to 60 bar in winter. {FILL}</p>")
    i = outline(p, "pump limit bar", 6)[0]["slice_id"]
    assert get_slice(p, i).content == get_slice(p, i).content
    assert get_slice(p, i + "+nothing~0-1") is None and get_slice(p, "+".join([i] * 7)) is None


def test_the_table_for_the_year_asked_about_comes_first():
    row = "<tr><td>Property, plant and equipment, net</td><td>{}</td></tr>"
    old = "<h2>Adjusted position</h2><table><tr><td>(in millions)</td><td>December 31, 2017</td></tr>" + row.format("12,672") + "<tr><td>Goodwill</td><td>5</td></tr></table>"
    new = "<h2>Position</h2><table><tr><td>(in millions)</td><td>December 31, 2018</td></tr>" + row.format("12,645") + "<tr><td>Goodwill</td><td>6</td></tr></table>"
    assert "12,645" in first(page(old + new), "property plant and equipment net December 31 2018")


def test_label_and_value_are_one_line():
    p = page("<dl><dt>Status:</dt><dd>Final</dd><dt>Python-Version:</dt><dd>3.9</dd></dl>")
    assert "Python-Version: 3.9" in "\n".join(s.content for s in p.slices)


def test_an_info_box_with_a_small_table_inside_stays_a_table():
    p = page("<table class='infobox'><tr><th>Born</th><td>April 26, 1917</td></tr><tr><th>Practice</th><td><table><tr><td>Firm (1955-2019)</td></tr></table></td></tr></table>")
    assert any(s.kind == "table" and "| Born | April 26, 1917 |" in s.content for s in p.slices)


def test_what_the_court_decided_is_in_the_first_part():
    p = page(f"<h1>Roe Ltd. v. Doe</h1><p>{FILL} The segregated school facilities were described by the plaintiffs as separate. {FILL}</p>"
             f"<h2>Opinion</h2><p>{FILL} We conclude that separate school facilities are inherently unequal. {FILL}</p>")
    assert "inherently unequal" in first(p, "Roe Ltd. v. Doe majority opinion segregated school facilities holding")


def test_release_day_may_differ_by_one():
    assert written("2024-12-25", 1).search("Posted 2024-12-24") and not written("2024-12-25").search("Posted 2024-12-24")


def test_a_place_is_not_taken_for_the_person_asked_about():
    from engine.facts import asks_about_someone, someone
    q = "explorer who gave his name to the longest river in Fooland birth date"
    p = page("<h1>Rivers of Fooland</h1><p>The coast was named after New World sailors. The Bar River was named for explorer Simon Bar, who followed it to the sea.</p>")
    assert someone([p], q, asks_about_someone(q)) == "Simon Bar"


def test_the_words_that_say_what_someone_is():
    from engine.search import kind_words
    assert kind_words("explorer who gave his name to the longest river birth date") == "explorer"


def test_a_role_changes_which_part_is_shown():
    from engine.rank import role_view
    p = page(f"<h2>Prices</h2><p>{FILL} The minimum charge is 5 USD per month. {FILL}</p><h2>Limits</h2><p>{FILL} The maximum memory is 128 MB for each request. {FILL}</p>", "Acme Jobs")
    assert "5 USD" in first(p, role_view("Acme Jobs review", "finance")).split("[...]")[0]
    assert "128 MB" in first(p, role_view("Acme Jobs review", "engineering")).split("[...]")[0]
    assert role_view("Acme Jobs review", None) == "Acme Jobs review"


ROWS = [("physics", 1956, "Ann Lee", "u1", ("Ann Lee", "London United Kingdom", "for the transistor effect", "woman")),
        ("physics", 1972, "Ann Lee", "u2", ("Ann Lee", "London United Kingdom", "for superconductivity", "woman")),
        ("physics", 1956, "Bo Chen", "u3", ("Bo Chen", "Amoy China", "for the transistor effect", "man"))]


def test_a_laureate_is_found_by_description():
    assert pick(ROWS, "Nobel physics transistor effect Amoy born laureate")[0][2] == "Bo Chen"
    assert pick(ROWS, "Ann Lee later Nobel physics superconductivity")[0][1] == 1972
    assert pick(ROWS, "Nobel physics laureate award year") == []


def test_short_ids_open_the_same_part():
    from server import brief
    p = page(f"<h2>One</h2><p>{FILL} The pump limit is 40 bar. {FILL}</p><h2>Two</h2><p>{FILL} The pump limit rises to 60 bar. {FILL}</p>")
    for o in outline(p, "pump limit bar", 6):
        assert get_slice(p, brief(o["slice_id"])).content == get_slice(p, o["slice_id"]).content


def test_a_small_hole_between_two_quotes_is_filled():
    from engine.rank import closed
    from engine.page import Slice
    s = Slice("s1-x", "section", "X", " ".join(f"This is plain sentence number {i} of the section." for i in range(40)))
    other = Slice("s2-y", "section", "Y", s.content)
    assert [x[2:] for x in closed([(2, s, 6, 7), (1, s, 0, 1), (1, other, 3, 4)])] == [(0, 7), (3, 4)]
    assert len(closed([(2, s, 0, 1), (1, s, 30, 31)])) == 2
