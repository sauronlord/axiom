import pytest

from engine.page import parse_html, pdf_page, sentences
from engine.rank import get_slice, outline


def page(body):
    return parse_html(f"<title>T</title><body>{body}</body>", "https://x.org/p")


def first(p, q):
    return get_slice(p, outline(p, q, 40)[0]["slice_id"])


def test_sentences_do_not_break_on_abbreviations_or_citations():
    t = "In Rafiyev v. Mukasey, 536 F.3d 853 (8th Cir. 2008), the U.S. court ruled. It cited Fig. 3 and J. Smith. Costs rose 3.5% then."
    assert sentences(t) == ["In Rafiyev v. Mukasey, 536 F.3d 853 (8th Cir. 2008), the U.S. court ruled.",
                            "It cited Fig. 3 and J. Smith.", "Costs rose 3.5% then."]


FILL = "The team met on several days to talk about plans. Many things were noted by the staff. " * 12


def test_first_choice_is_the_exact_sentence_word_for_word():
    s = "A landlord may hold no more than five weeks' rent as a deposit."
    p = page(f"<h2>Deposits</h2><p>{FILL}{s} {FILL}</p>")
    o = outline(p, "maximum deposit a landlord may hold", 40)
    assert s in o[0]["title"] and o[0]["kind"] == "section" and o[0]["tokens"] < 100
    assert s in get_slice(p, o[0]["slice_id"]).content
    assert any("~" not in x["slice_id"] for x in o)  # the whole section is still on offer


def test_passage_ids_work_without_the_query_and_bad_ones_fail():
    p = page(f"<h2>Deposits</h2><p>{FILL}</p>")
    sid = outline(p, "staff noted", 40)[0]["slice_id"]
    assert get_slice(p, sid).content and get_slice(p, sid).slice_id == sid
    base = sid.split("~")[0]
    for bad in ("~", "~9999", "~a", "~3-1", "~-1", "~0-99999", "~1~2", "~" + "9" * 5000):
        assert get_slice(p, base + bad) is None


def big_table():
    rows = "".join(f"<tr><td>Country{i}</td><td>{i * 1000}</td></tr>" for i in range(200))
    return ("<h2>Population list</h2><table><tr><th>Country</th><th>Population</th></tr>" + rows +
            "<tr><td>Iceland</td><td>391,810</td></tr></table><h2>References</h2><p>" +
            "Population census Iceland statistics population of Iceland. " * 5 + "</p>")


def test_one_row_of_a_big_table_comes_with_its_header():
    s = first(page(big_table()), "population of Iceland")
    assert s.kind == "table" and "| Country | Population |" in s.content and "| Iceland | 391,810 |" in s.content
    assert s.content.count("\n") < 8


def test_tiny_pages_do_not_get_extra_entries():
    assert len(outline(page("<h1>Hi</h1><p>Open at nine.</p>"), "open", 40)) == 1


LEFT = ["We present a method that is easier to optimize and can gain accu-", "racy from increased depth in all of the many experiments that we ran."]
LAYOUT = """
     model            top-1 err.     top-5 err.            Our second column talks about something else
     VGG-16             28.07          9.33                that goes on for several lines of plain text
     Google                            9.15                and never belongs inside the table on the left
     ResNet-152         21.43          5.71                because it is simply prose in a second column.
     Table 3. Error rates on validation.                   It ends here with one more line of words now.
"""


def test_pdf_columns_do_not_mix_and_blank_cells_stay_in_place():
    p = pdf_page([("\n".join(LEFT), LAYOUT)], "https://x.org/a.pdf", "Paper")
    t = next(s for s in p.slices if s.kind == "table")
    assert "| VGG-16 | 28.07 | 9.33 |" in t.content and "| Google |  | 9.15 |" in t.content
    assert "second column" not in t.content and "Table 3. Error rates" in t.title
    assert "gain accuracy from increased depth" in "\n".join(s.content for s in p.slices)


def test_pdf_headings_name_their_slices_and_powers_survive():
    p = pdf_page([("6.1 Machine Translation\nTraining cost was 2.3 · 1019 on a 1920×1080 screen.", "")], "https://x.org/a.pdf", "Paper")
    assert p.slices[0].title == "Page 1 > 6.1 Machine Translation"
    assert "2.3 · 10^19" in p.slices[0].content and "1920×1080" in p.slices[0].content


@pytest.mark.parametrize("q", ["", "???", "zzzz"])
def test_odd_queries_still_return_an_outline(q):
    assert outline(page(big_table()), q, 40)
