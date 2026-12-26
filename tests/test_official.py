"""The maker's own pages, locked pages and whole lists."""
from engine.page import parse_html, parse_text
from engine.rank import get_slice, outline, role_topic, subject_of
from engine.search import canon, makers


def hits(*urls):
    return [{"url": u, "title": "", "snippet": ""} for u in urls]


def test_the_makers_site_is_seen_from_the_results():
    assert makers("Supabase", hits("https://supabase.com/pricing", "https://example.com/supabase")) == ["supabase.com"]
    assert makers("Azure Functions", hits("https://learn.microsoft.com/a", "https://blog.example.com/azure")) == ["microsoft.com"]
    assert makers("Supabase", hits("https://supabase-reviews.com/a", "https://example.com/supabase")) == []


def test_the_occasion_for_asking_is_not_the_subject():
    assert subject_of("AWS Lambda launch review") == "AWS Lambda"
    assert subject_of("what is a purchase review") == "what is a purchase review"
    assert "encryption" in role_topic("security lead")


def test_regional_copies_are_one_page():
    assert canon("https://learn.microsoft.com/en-us/azure/x") == canon("https://learn.microsoft.com/en-gb/azure/x")
    assert canon("https://a.com/en-us/x") != canon("https://a.com/fr-fr/x")


def test_a_markdown_page_is_called_by_its_heading():
    assert parse_text("# Quotas in Amazon DynamoDB\n\nText.", "https://a.com/ServiceQuotas.md").title == "Quotas in Amazon DynamoDB"
    assert parse_text("Plain text.", "https://a.com/notes.txt").title == "notes.txt"


def test_a_locked_page_offers_nothing_as_content():
    p = parse_html("<title>Pump trips</title><h1>Pump trips</h1><p>Sign in to continue.</p><p>0 replies shown.</p>", "https://a.com/t/1")
    assert "login_required" in {w["code"] for w in p.warnings}
    assert not p.slices


def test_asking_for_the_reviews_gives_all_of_them_first():
    reviews = "".join(f"<h3>Reader {n}</h3><p>The kettle number {n} boils fast and the handle stays cool.</p>" for n in range(4))
    html = f"<title>Kettle</title><h1>Kettle</h1><p>A steel kettle for every kitchen, sold with a lid.</p><h2>Reviews</h2><p>What buyers of this kettle say about it after some months.</p>{reviews}<h2>Related</h2><p>Customer favourites: kettle lid, kettle stand.</p>"
    p = parse_html(html, "https://shop.example/kettle")
    first = get_slice(p, outline(p, "customer reviews of the Kettle", 5)[0]["slice_id"]).content
    print(first)
    assert "What buyers" in first and "Customer favourites" not in first


def test_a_knock_out_bracket_is_not_the_table_of_standings():
    blank = "<td></td>" * 9
    bracket = "".join(f"<tr><td></td><td>{a}</td><td>{n}</td>{blank}</tr>" for a, n in [("Italy", 1), ("France", 0), ("Ghana", 1), ("Spain", 2), ("Italy", 2), ("Togo", 0)])
    ranking = "<tr><th>Pos</th><th>Team</th><th>Pld</th><th>GF</th><th>GA</th></tr><tr><td>1</td><td>Italy</td><td>7</td><td>12</td><td>2</td></tr><tr><td>2</td><td>France</td><td>7</td><td>9</td><td>3</td></tr>"
    p = parse_html(f"<title>2006 Cup</title><h1>2006 Cup</h1><h2>Bracket</h2><table>{bracket}</table><h2>Tournament ranking</h2><table>{ranking}</table>", "https://a.com/cup")
    first = get_slice(p, outline(p, "2006 Cup final standings all rounds Italy goals for goals against", 5)[0]["slice_id"]).content
    assert "| 12 | 2 |" in first
