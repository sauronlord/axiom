"""The first piece an agent opens has to hold the fact that a short keyword search asks for."""
from engine.facts import asks_about_someone, key_lines, person, someone
from engine.library import encyclopedia, wanted
from engine.page import parse_html
from engine.rank import get_slice, outline


def page(body, title="T", url="https://example.org/p"):
    return parse_html(f"<html><head><title>{title}</title></head><body>{body}</body></html>", url)


def first(p, q):
    return get_slice(p, outline(p, q, 6)[0]["slice_id"]).content


def table(*rows):
    return "<table>" + "".join("<tr>" + "".join(f"<{'td' if n else 'th'}>{c}</{'td' if n else 'th'}>" for c in r) + "</tr>" for n, r in enumerate(rows)) + "</table>"


HISTORY = page("<h1>Zed releases</h1>" + table(
    ("Version", "Released", "End of life"), ("4.2.1", "2025-02-20", "2027-01-01"), ("4.2.0", "2025-01-30", "2027-01-01"), ("4.1.3", "2025-01-12", "2026-06-01"),
    ("4.1.0", "2024-06-04", "2026-06-01"), ("4.0.0", "2023-05-02", "2025-05-01"), ("4.3.0-rc1", "2025-01-29", "")), "Zed releases")


def test_a_list_of_releases_leads_with_the_first_release_of_the_series_asked_for():
    q = "newest Zed 4.x minor series first stable release as of January 31 2025"
    assert "| 4.2.0 | 2025-01-30 |" in first(HISTORY, q)
    assert "| 4.1.0 | 2024-06-04 |" in first(HISTORY, "previous to " + q)
    assert "| 4.1.0 | 2024-06-04 |" in first(HISTORY, q.replace("January 31", "January 15"))


def test_previous_and_counts():
    assert wanted("newest Zed version") == slice(0, 1)
    assert wanted("previous to latest LTS release line") == slice(1, 2)
    assert wanted("two newest Zed versions") == slice(0, 2)


def test_a_date_that_stands_only_in_a_heading_is_part_of_the_text():
    p = page("<h1>Zed 4.2.0</h1><h2>2025-01-30, Version 4.2.0</h2><p>We are excited to announce Zed 4.2.0.</p><h2>Fixes</h2><p>" + "Many small fixes in the parser. " * 30 + "</p>", "Zed 4.2.0 released")
    assert "2025-01-30" in first(p, "newest Zed minor version first stable release")


BRIDGE = page("<h1>Tarn Bridge</h1>" + table(("Tarn Bridge", "Tarn Bridge"), ("Architect", "Ada Marlowe"), ("Opened", "30 June 1894 ; 132 years ago"), ("Height", "65 m"))
              + "<p>Tarn Bridge is a bridge in Tarn.</p><h2>History</h2><p>" + "The history of the bridge and its opening ceremonies is long. " * 20
              + "</p><p>It was named after the engineer Jonas Whitlock, who surveyed the river.</p>", "Tarn Bridge - Encyclopedia")


def test_an_info_box_row_answers_when_something_opened_or_who_designed_it():
    assert "30 June 1894" in first(BRIDGE, "Tarn Bridge opening year bridge history")
    assert "Ada Marlowe" in first(BRIDGE, "Tarn Bridge architect design")
    assert "Jonas Whitlock" in first(BRIDGE, "Tarn Bridge namesake origin of name")


def test_no_fact_line_for_a_page_about_something_else():
    assert key_lines(BRIDGE, "Severn Tunnel opening year history") == []
    assert key_lines(BRIDGE, "how tall is Tarn Bridge") == []


def test_the_person_a_question_only_describes():
    q = "birth year of the engineer the Tarn Bridge is named for"
    assert asks_about_someone(q) == "name" and asks_about_someone("birth year of the architect who designed Tarn Bridge") == "design"
    assert asks_about_someone("Tarn Bridge architect") is None
    assert someone([BRIDGE], q, "name") == "Jonas Whitlock"
    assert someone([BRIDGE], "birth year of the architect who designed Tarn Bridge", "design") == "Ada Marlowe"
    life = page("<h1>Jonas Whitlock</h1><p>Jonas Whitlock (4 May 1831 – 2 June 1899) was an engineer.</p><h2>Career</h2><p>" + "He worked on bridges named in his honour. " * 30 + "</p>", "Jonas Whitlock - Encyclopedia")
    assert person(life) and not person(BRIDGE)
    assert "1831" in first(life, q)


def test_articles_guessed_from_keyword_searches():
    def titles(q):
        return [h["title"] for h in encyclopedia(q)]
    assert titles("1988 Seoul Summer Olympics overall medal table Hungary")[0] == "1988 Summer Olympics medal table"
    assert "Tower Bridge" in titles("Tower Bridge London opening year") and "Tower" not in titles("Tower Bridge London opening year")
    assert "James Webb Space Telescope" in titles("James Webb Space Telescope NASA launch year")


def test_a_court_page_leads_with_what_the_court_decided():
    p = page("<h1>Reed v. Cole</h1><p>MR. JUSTICE HALL delivered the opinion of the Court.</p><p>" + "The petitioner says the search of the shed was unlawful. " * 12
             + "</p><p>We hold that a search of a shed without a warrant is unlawful.</p><p>" + "The record shows the shed was locked. " * 12
             + "</p><p>MR. JUSTICE POOLE, dissenting.</p><p>We conclude that a search of a shed without a warrant is lawful, and the majority opinion is wrong on the search of the shed.</p>", "Reed v. Cole")
    assert "is unlawful" in first(p, "Reed v. Cole majority opinion search of a shed without a warrant holding")


def test_lone_headings_and_menus_are_not_offered():
    p = page("<nav><a href='/a'>Offers</a> <a href='/b'>Basket</a></nav><div>Shop</div><h1>Malt</h1><p>One bag makes a gallon of wort at a typical strength.</p><footer>Shop</footer>", "Malt | Shop")
    assert all(o["tokens"] >= 5 for o in outline(p, "malt bag", 6)) and len(outline(p, "malt bag", 6)) == 1
    assert outline(page("<h1>Hi</h1><p>Yes.</p>"), "yes", 6)  # a tiny page still offers what it has


def test_a_known_release_day_points_at_its_line():
    p = page("<h1>Lines</h1>" + table(("Zed", "Name", "First released", "Status"), ("v 24", "Kite", "May 06, 2025", "LTS"), ("v 22", "Jay", "Apr 24, 2024", "LTS"), ("v 20", "Ibis", "Apr 18, 2023", "End of life")))
    o = outline(p, "previous to latest Zed LTS release line as of June 1, 2025", 6, [("20", "2023-04-18")])
    assert "Apr 18, 2023" in get_slice(p, o[0]["slice_id"]).content
    assert outline(p, "Zed names", 6, []) and outline(p, "Zed names", 6, [("20", "1999-01-01")])


def test_a_short_part_is_offered_whole_and_first():
    p = page("<h1>Pump trips</h1><p>14 replies. Page 1 of 2.</p><p>Reply 1. Clean the inlet screen.</p><p>Reply 2. Leave the setting at 9 A.</p><h2>Rules</h2><p>" + "Please be kind to other people when you write replies here. " * 40 + "</p>", "Pump trips")
    text = first(p, "pump trips replies page")
    assert "Page 1 of 2" in text and "9 A" in text


def test_an_untitled_balance_sheet_beats_a_note_with_the_same_line():
    note = table(("", "Gross", "Offset", "Net", "Collateral"), ("Total assets", "3,022", "0", "3,022", "109"), ("Total assets", "4,135", "0", "4,135", "67"), ("Repurchase agreements", "1,595", "0", "1,595", "0"))
    sheet = table(("(In Millions)", "Dec 25, 2021", "Dec 26, 2020"), ("Cash and cash equivalents", "$4,827", "$5,865"), ("Accounts receivable", "9,457", "6,782"), ("Inventories", "10,776", "8,427"),
                  ("Total current assets", "57,718", "47,249"), ("Goodwill", "26,963", "26,971"), ("Total assets", "$168,406", "$153,091"), ("Total liabilities", "73,015", "72,053"), ("Retained earnings", "68,265", "56,268"))
    p = page("<h1>Form 10-K</h1><p>Gross amounts not offset in the consolidated balance sheets at December 25, 2021.</p>" + note + "<p>" + "Notes to the accounts. " * 60 + "</p>" + sheet, "Acme 10-K")
    assert "168,406" in first(p, "Acme FY2021 Form 10-K Consolidated Balance Sheets total assets December 25 2021")
