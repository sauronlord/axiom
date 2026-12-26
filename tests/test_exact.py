"""Both sides of a difference, the newest edition, rows with units, and results that would only cost the reader more."""
from engine.library import which_product
from engine.page import parse_html, parse_text
from engine.rank import get_slice, outline, printed_row, repeats, sides
from engine.rank import name as named
from engine.search import telling

FILL = "Plain words about nothing in particular fill this space so that the part is long enough to be cut. " * 8


def page(body, title="Doc", url="https://x.test/a"):
    return parse_html(f"<html><head><title>{title}</title></head><body>{body}</body></html>", url)


def first(p, q):
    return get_slice(p, outline(p, q, 3)[0]["slice_id"]).content


def test_the_two_sides_of_a_question():
    a, b = sides("Quill stamp without zone versus stamp with zone input handling")
    assert a.search("a stamp without zone is") and not a.search("a stamp with zone is") and b.search("stamp with zone")
    a, b = sides("difference between HALT and STOP")
    assert a.search("HALT ends it") and b.search("STOP can wait")
    a, b = sides("loop variables before Quill 3.2 versus Quill 3.2")
    assert a.search("Previously there was one") and b.search("Each pass now has its own")
    assert sides("Smith v. Jones ruling on searches") is None and sides("height of the tower") is None


def test_a_difference_shows_both_sides():
    p = page(f"<h2>Plain</h2><p>{FILL} With --keep-all, folding keeps every draft of the folder in a separate archive. {FILL}</p>"
             f"<h2>Strict</h2><p>{FILL} With --keep-none, the program refuses and exits with status seven when drafts remain. {FILL}</p>"
             f"<h2>Folding</h2><p>{FILL} Folding behaviour and folding options are described with folding examples. {FILL}</p>")
    s = first(p, "folding --keep-all versus --keep-none behaviour difference")
    assert "separate archive" in s and "status seven" in s


def test_a_row_is_found_whatever_unit_stands_in_its_label():
    rows = "".join(f"<tr><td>Thing {i} (km)</td><td>{i * 7}.5</td></tr>" for i in range(30))
    p = page(f"<h1>Orb Fact Sheet</h1><table><tr><th></th><th>Orb</th></tr><tr><td>Length of day (hrs)</td><td>16.11</td></tr>{rows}</table><p>Orbs fact table, metric.</p><p>Length sheet of facts for the Orb day.</p>", "Orb Fact Sheet")
    assert "16.11" in first(p, "Orb fact sheet length of day hours")


def test_a_printed_row_counts_as_a_row():
    asked = set(named("Foldnet paper Foldnet Large-101-XT mask score"))
    assert printed_row("Foldnet Large-101-XT 37.1 60.0 39.4 16.9", asked) and not printed_row("Foldnet Large-101-XT was trained on 8 machines", asked)
    assert not printed_row("Foldnet Small-50-XT 33.1 54.0 34.4 12.9", asked)


def test_the_newest_edition_on_a_page_of_many():
    p = page("<h1>World Calm Report</h1>" + "".join(f"<h2>{y} report</h2><p>The calmest country in the {y} World Calm Report was {c}. {FILL}</p>" for y, c in ((2023, "Arden"), (2024, "Brell"), (2025, "Corvia"), (2026, "Dunmar"))))
    assert "Dunmar" in first(p, "latest World Calm Report calmest country") and "Brell" in first(p, "2024 World Calm Report calmest country")


def test_every_winner_with_a_heading_of_its_own():
    names = ["Slow Rivers of Glass", "On Counting Small Birds", "A Theory of Wet Paint", "Seven Ways to Fold", "Maps Without Any Roads"]
    p = page("<h1>Paper Awards 2026</h1><p>We are glad to announce the paper awards of this year, chosen by a panel of twelve readers.</p>" + "".join(f"<h3>{n}</h3><p>Writer {i} and Friend {i}</p><p>{FILL}</p>" for i, n in enumerate(names)), "Paper Awards 2026")
    s = first(p, "latest paper awards")
    assert all(n in s for n in names) and s.count("Plain words") == 0


def test_a_page_that_says_its_own_version_is_replaced():
    p = page("<h1>Glyphs 14.0</h1><p>Version 14.0 has been superseded by the <a href='/latest/'>latest version</a>.</p><p>It adds signs.</p>", "Glyphs 14.0")
    assert p.superseded_by == "https://x.test/latest/"
    q = page("<h1>Glyphs 14.0</h1><p>Lamp 3 has been superseded by <a href='/lamp4'>Lamp 4</a>.</p>", "Glyphs 14.0")
    assert not q.superseded_by


def result(p, **more):
    return 1.0, {"url": p.url, "page": p, **more}, {}


def test_a_copy_and_a_page_without_the_name_are_left_out():
    text = "".join(f"<p>Paragraph {i} of the Quillmark manual explains how the feature numbered {i} behaves in daily use.</p>" for i in range(9))
    a, copy = page(text, "Quillmark manual", "https://q.test/19/a"), page(text, "Quillmark manual", "https://q.test/devel/a")
    other = page(f"<p>{FILL}</p>", "Pens", "https://pens.test/")
    assert repeats(copy, a) and not repeats(other, a)
    assert [x[1]["url"] for x in telling([result(a), result(copy), result(other)], "how does Quillmark behave")] == ["https://q.test/19/a"]
    assert len(telling([result(other), result(a)], "how does Quillmark behave")) == 2  # what stands first is never judged by what follows


def test_a_product_that_starts_with_a_small_letter():
    assert which_product("newest macOS major version", {"macos", "major"})[0] == "macos"
