"""Tables, raised numbers and version numbers as a page shows them, on made-up pages."""
from engine.extreme import amount
from engine.page import parse_html
from engine.rank import cut, missing_names, outline, get_slice, units


def table(rows, title="Figures"):
    return parse_html(f"<title>{title}</title><h1>{title}</h1><table>{rows}</table>", "https://t.test/x")


def test_amounts_in_brackets_are_losses():
    assert amount("(45)") == -45 and amount("$ (1,200)") == -1200 and amount("(3.5%)") == -3.5
    assert amount("45 (2019)") == 45 and amount("12") == 12


def test_powers_keep_their_mark_and_ordinals_do_not_get_one():
    text = parse_html("<title>Keys</title><p>There are 2<sup>128</sup> keys, about 10<sup>-3</sup> m<sup>2</sup> of paper, in the 21<sup>st</sup> century.</p>", "https://t.test/k").text
    assert "2^128" in text and "10^-3" in text and "m^2" in text and "^st" not in text


def test_a_second_heading_row_is_joined_to_the_first():
    p = table("<tr><th>State</th><th colspan=2>Price in cents</th><th colspan=2>Sales in units</th></tr><tr><th></th><th>May</th><th>June</th><th>May</th><th>June</th></tr>"
              "<tr><td>Ohio</td><td>12.1</td><td>13.4</td><td>900</td><td>910</td></tr><tr><td>Iowa</td><td>10.1</td><td>11.4</td><td>300</td><td>310</td></tr>")
    s = next(s for s in p.slices if s.kind == "table")
    head = s.content.split("\n")[0]
    assert "Price in cents June" in head and "Sales in units May" in head


def test_a_short_month_in_the_table_is_the_month_asked_for():
    p = table("<tr><th>Month</th><th>Visitors</th></tr><tr><td>Aug</td><td>10</td></tr><tr><td>Sep</td><td>12</td></tr>", "Visitors to Quill")
    assert missing_names(p, "How many visitors came to Quill in September?") == []


def test_a_row_comes_with_the_name_of_its_group():
    p = table("<tr><th>Plan item</th><th>Amount</th></tr><tr><td colspan=2>Free</td></tr><tr><td>Projects</td><td>3</td></tr><tr><td colspan=2>Team</td></tr><tr><td>Projects</td><td>50</td></tr>")
    s = next(s for s in p.slices if s.kind == "table")
    body = units(s)[1]
    row = next(i for i, u in enumerate(body) if "50" in u)
    assert "Team" in cut(s, 0, picks=[row]).content and "Free" not in cut(s, 0, picks=[row]).content


def test_the_version_named_is_the_version_given():
    rows = "".join(f"<tr><td>{v}</td><td>{d}</td></tr>" for v, d in (("8.24.0", "June 1, 2026"), ("8.0.0", "March 20, 2023"), ("7.88.1", "February 20, 2023"), ("7.88.0", "February 15, 2023"), ("7.87.0", "December 21, 2022"), ("7.86.0", "October 26, 2022"), *((f"7.{n}.0", f"October {n % 28 + 1}, {1935 + n}") for n in range(85, 5, -1))))
    p = table(f"<tr><th>Version</th><th>Release date</th></tr>{rows}", "Quill releases")
    first = get_slice(p, outline(p, "Quill 7.88.0 release date", 3)[0]["slice_id"]).content
    assert "February 15, 2023" in first and "June 1, 2026" not in first


def test_a_name_that_turns_private_when_connecting_is_refused(monkeypatch):
    import asyncio, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import pytest
    from engine import fetch

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"secret")

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    async def passed(url):  # the first look-up gave a public address
        return None

    async def run():
        f = fetch.Fetcher()
        try:
            return await f.raw(f"http://127.0.0.1:{server.server_port}/")
        finally:
            await f.close()
    monkeypatch.setattr(fetch, "check_url", passed)
    monkeypatch.delenv("ENGINE_ALLOW_PRIVATE", raising=False)
    try:
        with pytest.raises(fetch.EngineError) as e:
            asyncio.run(run())
        assert e.value.code == "blocked"
    finally:
        server.shutdown()


def test_a_question_about_a_size_gets_the_line_with_a_measurement():
    p = parse_html("<title>Bags - Quill Air</title><h2>Carry-on allowance</h2><p>Each passenger flying with Quill Air can bring 1 carry-on bag and 1 personal item, and the size limit applies to every carry-on bag.</p>"
                   "<h2>Restrictions</h2><p>Carry-on bags may not exceed 22” x 14” x 9” (56 cm x 35 cm x 23 cm).</p><h2>Liquids</h2><p>Limit liquids in the bag to small bottles.</p>", "https://quill.test/bags")
    assert "22”" in get_slice(p, outline(p, "carry-on bag size limit Quill Air", 3)[0]["slice_id"]).content


def test_in_addition_to_a_thing_is_about_other_things():
    p = parse_html("<title>Proceedings of Quill 2026</title><h2>Program</h2><p>In addition to the main conference papers, the Quill program also includes 4 papers accepted by a journal and 27 papers accepted by another.</p>"
                   "<h2>Message from the chairs</h2><p>In total, there are 2,296 papers accepted to the main conference and 2,163 accepted to Findings.</p><h2>Venue</h2><p>The conference was held by the sea.</p>", "https://quill.test/p")
    from engine.rank import rank_all
    _, s, i = rank_all(p, "Quill proceedings: papers accepted at the main conference")[1][0]
    assert units(s)[1][i].startswith("In total, there are 2,296")
