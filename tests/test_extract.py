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


def test_answer_beats_a_caption_that_only_repeats_the_question():
    p = page(f"<h2>Growth</h2><p>{FILL}</p><img alt='World population figures, 1950-2017' src=x><p>World population figures, 1950-2017</p>"
             f"<p>{FILL} World population reached 2.5 billion in 1950. {FILL}</p>")
    assert "2.5 billion" in outline(p, "world population in 1950", 40)[0]["title"]


def test_words_about_the_question_do_not_steer_the_match():
    p = page(f"<h2>Access</h2><p>{FILL} Traditional definitions of a term vary by context. {FILL} Least privilege means giving only needed access. {FILL}</p>")
    assert "Least privilege means" in outline(p, "definition of least privilege", 40)[0]["title"]


def test_pdf_label_split_by_a_wide_gap_does_not_add_a_column():
    lay = """
     method                          top-1 err.    top-5 err.
     VGG [41]       (v5)               24.4          7.1
     PReLU-net [13]                    21.59         5.71
     ResNet-101                        19.87         4.60
     ResNet-152                        19.38         4.49
"""
    t = next(s for s in pdf_page([("x", lay)], "https://x.org/a.pdf", "P").slices if s.kind == "table")
    assert "| method | top-1 err. | top-5 err. |" in t.content and "| ResNet-152 | 19.38 | 4.49 |" in t.content and "| VGG [41] (v5) | 24.4 | 7.1 |" in t.content


def test_numbered_captions_stay_in_one_piece():
    assert sentences("Table 4. Error rates on validation. We then test.") == ["Table 4. Error rates on validation.", "We then test."]


def test_pdf_table_keeps_its_header_across_a_group_label():
    lay = """
     System                  Dev F1     Test F1
             Top Systems
     Human                    91.2        91.2
     nlnet                    88.5        93.0
     Large model              93.1        94.2
"""
    t = next(s for s in pdf_page([("x", lay)], "https://x.org/a.pdf", "P").slices if s.kind == "table")
    assert t.content.startswith("| System | Dev F1 | Test F1 |") and "| nlnet | 88.5 | 93.0 |" in t.content


def test_two_row_pdf_table_counts_when_it_has_a_caption():
    lay = """
     Table 2: Number of parameters (in millions).
     Network                    A       B       C
     Number of parameters      133     134     144
"""
    t = next(s for s in pdf_page([("x", lay)], "https://x.org/a.pdf", "P").slices if s.kind == "table")
    assert "| Number of parameters | 133 | 134 | 144 |" in t.content and "Table 2" in t.title


def test_best_whole_section_stays_near_the_top():
    p = page("".join(f"<h2>Upload limit {i}</h2><p>{FILL} The upload limit was discussed in group {i}. {FILL}</p>" for i in range(8)))
    o = outline(p, "upload limit", 40)
    assert "~" in o[0]["slice_id"] and "~" not in o[1]["slice_id"]
    assert sum("~" in x["slice_id"] for x in o) <= 2 and all(len(x["title"]) < 260 for x in o)


def test_sentence_counts_more_inside_the_section_about_the_subject():
    pad = "It is worth reading the notes on this in full before a change. " * 8
    p = page(f"<h2>Settings</h2><dl><dt>shared_buffers</dt><dd>Sets how much memory is used. The default is 128 megabytes. {pad}</dd>"
             f"<dt>work_mem</dt><dd>Unlike shared_buffers, the default value is 4 megabytes here. {pad}</dd></dl>")
    assert "128 megabytes" in "".join(get_slice(p, x["slice_id"]).content for x in outline(p, "default value of shared_buffers", 40)[:3])


def test_hard_wrapped_text_is_quoted_as_whole_sentences_but_code_keeps_its_lines():
    txt = "\n".join(["   The code MUST expire shortly after it is issued to mitigate the", "   risk of leaks.  A maximum authorization code lifetime of 10",
                     "   minutes is RECOMMENDED.  The client MUST NOT use the code more", "   than once.  If it is used more than once, the server MUST deny the",
                     "   request and SHOULD revoke all tokens that were issued before it", "   on the basis of that code, as described in the later sections of", "   this same document and its errata."])
    p = page(f"<h2>Codes</h2><pre>{txt}</pre>")
    assert "A maximum authorization code lifetime of 10 minutes is RECOMMENDED." in p.slices[0].content
    code = "def handler(event):\n    value = compute(event['x'], 3)\n    if value:\n        return {'ok': value}\n    raise KeyError(event)\n    done = finish(value, True)"
    assert "value = compute(event['x'], 3)\n" in page(f"<h2>Code</h2><pre>{code}</pre>").slices[0].content


def test_row_named_in_the_question_wins():
    rows = "".join(f"<tr><td>{y}</td><td>{y - 1900},{y % 7}00</td></tr>" for y in range(1900, 2000, 10))
    p = page(f"<h2>World population</h2><p>World population figures, 1950 to 2017. {FILL}</p><h2>Past population</h2>"
             f"<table><tr><th>Year</th><th>World</th></tr>{rows}</table>")
    assert "| 1950 | 50," in first(p, "world population in 1950").content


def test_long_section_names_are_shortened_at_a_word():
    from engine.rank import short_name
    t = "Page 6 > Table 4. Error rates (%) of single-model results on the ImageNet validation set"
    assert short_name(t) == "Table 4. Error rates (%) of single-model results on the..."
    assert short_name("Limits > Uploads") == "Limits > Uploads"


def table(lay):
    return next(s for s in pdf_page([("x", lay)], "https://x.org/a.pdf", "P").slices if s.kind == "table").content


def test_two_line_pdf_headings_are_joined():
    t = table("""
                 System                         Dev             Test
                                        EM     F1     EM     F1
         Top Leaderboard Systems (Dec 10th, 2018)
   Human                                          -         -      82.3   91.2
   #1 Ensemble - nlnet                      -         -      86.0   91.7
   R.M. Reader (Ensemble)           81.2   87.9   82.3   88.5
   Large (Ens.+TriviaQA)            86.2   92.2   87.4   93.2
""")
    assert t.startswith("| System | Dev EM | Dev F1 | Test EM | Test F1 |")
    assert "| Large (Ens.+TriviaQA) | 86.2 | 92.2 | 87.4 | 93.2 |" in t


def test_unknown_pdf_headings_stay_blank_instead_of_borrowing_a_row():
    t = table("""
     Alpha          1.2      3.4
     Beta           5.6      7.8
     Gamma          9.1      2.3
""")
    assert t.split("\n")[0] == "|  |  |  |" and "| Alpha | 1.2 | 3.4 |" in t


def test_years_can_be_headings():
    t = table("""
     Region         2019     2020
     North          5.6      7.8
     South          9.1      2.3
""")
    assert t.startswith("| Region | 2019 | 2020 |")
