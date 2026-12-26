"""The thing named in the question must be the thing the answer is about."""
import pytest

from engine.page import parse_html
from engine.rank import get_slice, missing_names, outline

FILL = "The team met on several days to talk about plans. Many things were noted by the staff. " * 12


def page(body):
    return parse_html(f"<title>T</title><body>{body}</body>", "https://x.org/p")


def quote(p, q):
    return get_slice(p, outline(p, q, 40)[0]["slice_id"]).content


def table(head, *rows):
    tr = lambda cells, t: "<tr>" + "".join(f"<{t}>{c}</{t}>" for c in cells) + "</tr>"
    return "<table>" + tr(head, "th") + "".join(tr(r, "td") for r in rows) + "</table>"


def products():
    return page(
        f"<h1>Pricing</h1><p>{FILL} You need Boxes and Boxflows on the Paid plan, and Boxes KV too.</p>"
        "<h2>Boxes</h2>" + table(["", "Requests", "Duration"], ["Free", "100 per day", "No charge"], ["Standard", "10 million included, then $0.30 per million", "No charge"]) +
        "<h2>Boxes KV</h2>" + table(["", "Free plan", "Paid plan"], ["Requests read", "50 per day", "3 million, then $0.50 per million requests"], ["Requests stored", "1", "2"]) +
        "<h2>Boxflows</h2>" + table(["Unit", "Boxes Free", "Boxes Paid"], ["Requests (millions)", "7 per day (shared with Boxes requests)", "9 million included, then $0.70 per additional million requests"], ["Storage", "1", "2"]))


@pytest.mark.parametrize("q,want", [
    ("Boxes price per million requests", "$0.30"),
    ("Boxes KV price per million requests", "$0.50"),
    ("Boxflows price per million requests", "$0.70"),
    ("boxes paid price per additional million requests", "$0.30"),
])
def test_the_named_section_beats_its_neighbours(q, want):
    assert want in quote(products(), q)


def names_table():
    rows = [["Nova", "210"], ["Nova Max", "340"], ["Nova Max Lite", "120"], ["Novara", "555"], ["West Nova", "777"], ["X-4", "41"], ["X-4o", "42"], ["S24", "61"], ["S24+", "62"]]
    return page("<h2>Battery</h2>" + table(["Model", "Battery hours"], *[[f"Other {i}", str(1000 + i)] for i in range(30)], *rows))


@pytest.mark.parametrize("name,hours", [("Nova", 210), ("Nova Max", 340), ("Nova Max Lite", 120), ("Novara", 555), ("West Nova", 777), ("X-4", 41), ("X-4o", 42), ("S24", 61), ("S24+", 62)])
def test_near_identical_rows_are_told_apart(name, hours):
    p = names_table()
    assert f"| {name} | {hours} |" == quote(p, f"{name} battery hours").split("\n")[2]
    assert outline(p, f"battery hours of the {name}", 40)[0]["title"].startswith(f"Exact match: {name}, {hours}")


def test_near_identical_names_in_prose():
    p = page(f"<h2>Life</h2><p>{FILL} The Nova Max runs for 34 hours of battery life. {FILL} The Nova runs for 21 hours of battery life. {FILL}</p>"
             "<h2>Nova Max</h2><p>It is big.</p><h2>Nova</h2><p>It is small.</p>")
    assert "The Nova runs for 21" in outline(p, "how many hours of battery life does the Nova have", 40)[0]["title"]
    assert "The Nova Max runs for 34" in outline(p, "how many hours of battery life does the Nova Max have", 40)[0]["title"]


@pytest.mark.parametrize("q,gone", [("battery hours of the X-5", ["X-5"]), ("battery hours of the Zephyr", ["Zephyr"]), ("Battery hours of the Nova", []), ("battery hours of the X-4", []), ("Other 5 battery hours", [])])
def test_a_name_that_is_not_on_the_page_is_reported(q, gone):
    p = names_table()
    assert missing_names(p, q) == gone
    assert outline(p, q, 40)[0]["title"].startswith("Exact match") is not bool(gone)


def test_a_missing_number_after_a_name():
    p = page(f"<h2>Phones</h2><p>{FILL} The Fone 16 lasts 22 hours. In 17 days it sold out. {FILL}</p>")
    assert missing_names(p, "how long does the Fone 17 last") == ["Fone 17"]
    assert missing_names(p, "how long does the Fone 16 last") == []
    assert missing_names(p, "Section 17 battery") == []  # no numbered sections here to confuse it with


def test_everyday_headings_do_not_hide_an_answer_elsewhere():
    p = page(f"<h2>Upload limits</h2><p>{FILL} The upload limits apply to all.</p><h2>Accounts</h2><p>{FILL} New accounts have an upload limit of 250 MB per file. {FILL}</p>")
    assert "250 MB" in outline(p, "upload limits in MB per file for new accounts", 40)[0]["title"]


def test_asking_about_two_names_keeps_both():
    p = names_table()
    s = quote(p, "battery hours Nova and Nova Max")
    assert "| Nova | 210 |" in s and "| Nova Max | 340 |" in s


def test_the_page_title_is_not_one_product_among_its_sections():
    p = page(f"<h1>Nova Board</h1><p>{FILL} The Nova Board is small. People like the Nova Board.</p><h2>Hardware</h2><p>{FILL}</p>"
             f"<h3>Memory</h3><p>{FILL} The Nova Board 5 comes with 16 GB of memory. {FILL}</p><h2>History</h2><p>{FILL} The Nova Board began in 2012.</p>")
    assert "16 GB" in outline(p, "how much memory does the Nova Board 5 have", 40)[0]["title"]


def test_it_belongs_to_the_thing_named_before_it():
    p = page(f"<h2>Boards</h2><p>{FILL}</p><ul><li>The Nova 500 (2024) is based on the N5. It has a fast processor and 8 GB of memory.</li>"
             f"<li>The Nova 500+ (2025) is based on the N5. It has the same fast processor as the Nova 500, and 16 GB of memory.</li></ul><p>{FILL}</p>")
    a, b = (outline(p, f"Nova {x} memory and processor", 40)[0]["title"] for x in ("500", "500+"))
    assert "The Nova 500 (2024)" in a and "8 GB" in a and "The Nova 500+ (2025)" in b and "16 GB" in b


def test_counts_written_as_words_are_numbers():
    p = page(f"<h2>Storage</h2><p>{FILL} Cold and One-Box storage suit objects over 128 KB. {FILL} One-Box storage keeps data in only one building. {FILL}</p>")
    assert "only one building" in outline(p, "One-Box storage number of buildings data is kept in", 40)[0]["title"]


def md(text):
    from engine.page import parse_text
    return parse_text(text, "https://x.org/a.md")


def test_markdown_tables_are_quoted_row_by_row():
    rows = "\n".join(f"| {n} | \\${c} | {m} GB |" for n, c, m in [("Small", 15, 2), ("Large", 110, 8), ("XL", 210, 16), ("2XL", 410, 32), ("12XL", 2800, 192), *[(f"Old {i}", i, i) for i in range(500, 512)]])
    p = md(f"# Compute\n\n{FILL} We charge hourly for compute.\n\n## Sizes\n\n{FILL}\n\n| Compute size | Hourly price | Memory |\n| :--- | :---: | --- |\n{rows}\n\nLarger sizes suit big work. {FILL}\n")
    for n, m in [("Large", "8 GB"), ("XL", "16 GB"), ("2XL", "32 GB"), ("12XL", "192 GB")]:
        o = outline(p, f"{n} compute size memory", 40)[0]
        assert o["kind"] == "table" and o["title"].startswith(f"Exact match: {n}, ") and m in o["title"]
        assert get_slice(p, o["slice_id"]).content.startswith("| Compute size | Hourly price | Memory |")


def test_row_names_with_a_rank_before_or_extra_words_after():
    p = page(f"<h1>Long rivers</h1><p>{FILL} The Nova seen from a boat, whose length amazes. Rivers like the Nova look longer.</p><h2>List</h2>" +
             table(["#", "River", "Length (km)"], *[[f"{i}.", f"Water{i}", str(3000 - i)] for i in range(3, 30)], ["1.", "Nova – Upper Nova – Kag", "6650"], ["2.", "Blue Nova", "1600"]))
    assert "6650" in outline(p, "length of the Nova", 40)[0]["title"]
    assert outline(p, "length of the Blue Nova", 40)[0]["title"].startswith("Exact match: 2., Blue Nova")


def test_a_label_before_a_colon_names_its_line():
    p = md(f"# Plans\n\n{FILL}\n\n## Projects\n\n- **Free**: 100 projects\n- **Launch**: 300 projects\n- **Scale**: 1,000 projects\n\n{FILL}\n\n## Moving\n\n{FILL} You can load a dump into a new project in another Free plan account, if it fits the 1 GB limit of the Free plan. {FILL}\n")
    assert "100 projects" in outline(p, "how many projects on the Free plan", 40)[0]["title"]
    assert "300 projects" in outline(p, "how many projects on the Launch plan", 40)[0]["title"]


def test_a_made_up_name_at_the_start_of_the_question():
    p = names_table()
    assert missing_names(p, "Pitts Nova battery hours") == ["Pitts"]
    assert missing_names(p, "Maximum Nova battery hours") == [] and missing_names(p, "Battery life") == []


def test_accents_do_not_hide_a_name():
    p = page("<h2>Airports</h2>" + table(["#", "Airport", "Passengers"], *[[f"{i}.", f"Port {i}", str(i * 7)] for i in range(3, 40)], ["2.", "Nova Gökçen Airport", "4841"], ["1.", "Nova Airport", "8443"]))
    assert missing_names(p, "Nova Gokcen Airport passengers") == [] == missing_names(p, "Nova Gökçen Airport passengers")
    assert "4841" in outline(p, "Nova Gokcen Airport passengers", 40)[0]["title"]
    assert "8443" in outline(p, "Nova Airport passengers", 40)[0]["title"]


def test_roman_numerals():
    rows = [["3", "Gash I Hidden Peak", "8080"], ["4", "Gash II K4", "8035"], ["5", "Gash III K3a", "7946"], ["6", "Gash IV K3", "7932"], ["7", "Ontar", "244"], ["8", "Super", "406"]]
    p = page(f"<h1>Peaks</h1><p>{FILL} Lakes such as Lake Eyre (maximum area 9,500, depth 6) are left out, unlike Lake Ontar.</p><h2>List</h2>" + table(["#", "Name", "Height or depth"], *[[str(i), f"Rock{i}", str(i)] for i in range(20, 50)], *rows))
    for n, h in [("Gash I", "8080"), ("Gash II", "8035"), ("Gash III", "7946"), ("Gash IV", "7932")]:
        assert h in outline(p, f"height of {n}", 40)[0]["title"]


def test_a_missing_model_number_with_four_digits():
    p = page(f"<h2>Cards</h2><p>{FILL} The RTX 4090 costs $1,599. {FILL}</p>")
    assert missing_names(p, "RTX 4095 launch price") == ["RTX 4095"] and missing_names(p, "RTX 4090 launch price") == []
    assert missing_names(p, "RTX prices in 2019") == []


def test_the_best_line_of_a_whole_slice_is_known():
    from engine.rank import best_line
    p = products()
    s = get_slice(p, outline(p, "Boxes Standard price per million requests", 40)[0]["slice_id"])
    assert best_line(p, "Boxes Standard price per million requests", s).startswith("| Standard |")
    assert best_line(p, "zzzz", s) == ""


def test_a_word_that_starts_a_sentence_is_not_a_missing_name():
    p = page("<h1>Rivers</h1><p>The Severn is 354 km long.</p>")
    assert missing_names(p, "How long is the Severn? Use the main table. Give the length.") == []
