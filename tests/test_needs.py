"""What a role needs from a page, and which of the maker's pages is about it."""
from engine.needs import digest, kind_of_page, links_to, names_product
from engine.page import parse_html, unfilled
from engine.rank import get_slice, outline, role_view
from engine.search import region_free

SITE = "https://zorq.example/"


def page(body, path="pricing", title="Zorq pricing"):
    return parse_html(f"<html><head><title>{title}</title></head><body><h1>{title}</h1>{body}</body></html>", SITE + path)


def test_a_price_list_comes_before_a_bill_worked_out_for_someone():
    p = page("""<h2>Example 1</h2><table><tr><th>Item</th><th>Monthly cost</th></tr><tr><td>Requests</td><td>(15,000,000 - 1,000,000) / 1,000,000 * $0.30 = $4.20</td></tr><tr><td>Total</td><td>$9.20</td></tr></table>
        <h2>Rates</h2><table><tr><th>Item</th><th>Price</th></tr><tr><td>Requests</td><td>$0.30 per million</td></tr><tr><td>Storage</td><td>$0.02 per GB</td></tr></table>
        <h2>Free use</h2><p>The first 1 million requests each month are free.</p><h2>Billing</h2><p>Usage is billed monthly and rounded up to the nearest second.</p>""")
    met, part = digest(p, "finance")
    assert met >= {"rate", "free", "rule"}
    assert "$0.30 per million" in part.content and "1 million requests" in part.content and "$9.20" not in part.content
    assert get_slice(p, part.slice_id).content == part.content


def test_the_first_part_for_an_engineer_holds_limits_and_no_commands():
    p = page("""<h2>Runtime</h2><p>A job can use at most 512 MB of memory.</p><p>The maximum duration of a job is 15 minutes.</p>
        <h2>Set the memory limit</h2><pre>zorq update --memory 256 --limit 10</pre><h2>Traffic</h2><p>Up to 40 jobs run concurrently, and a payload is limited to 6 MB.</p>""", "limits", "Zorq limits")
    text = get_slice(p, outline(p, role_view("Zorq launch review", "engineering"), 3)[0]["slice_id"]).content
    assert "512 MB" in text and "15 minutes" in text and "6 MB" in text and "zorq update" not in text


def test_the_page_for_the_whole_product_fits_better_than_one_for_a_part():
    fit = lambda path, kind="engineering": kind_of_page(SITE + path, kind, "Zorq Run production review")
    assert fit("run/quotas") > fit("run/docs/configuring/jobs/memory-limits") > fit("run/docs/quickstart") == 0
    assert fit("docs/spend-limits") == 0  # a limit on money
    assert fit("run/pricing", "finance") == 1


def test_a_short_name_is_not_found_by_accident():
    assert names_product(SITE + "s3/quotas", "", "Amazon S3 launch review")
    assert not names_product(SITE + "pipelines/limits", "3 kinds of limits", "Amazon S3 launch review")


def test_the_makers_pages_lead_to_its_page_of_limits():
    p = page('<p><a href="/run/quotas?hl=en">Quotas</a> <a href="/blog/limits">Post</a> <a href="/run/start">Start</a></p>', "run", "Zorq Run")
    assert links_to([p], "engineering", "Zorq Run review", ()) == [SITE + "run/quotas"]


def test_a_table_without_its_values_is_noticed():
    table = lambda value: "<table><tr><th>Limit</th><th>Value</th></tr>" + "".join(f"<tr><td>Limit number {n}</td><td>{value}</td></tr>" for n in range(10)) + "</table>"
    assert unfilled(page(table(""))) and not unfilled(page(table("5 MB")))


def test_the_address_for_ones_own_country_is_not_cited():
    assert region_free(SITE + "connect/pricing", SITE + "in/connect/pricing") == SITE + "connect/pricing"
    assert region_free(SITE + "old", SITE + "new") == SITE + "new"


def test_another_products_prices_are_left_out_when_better_pages_remain():
    from engine.search import worth_reading
    from engine.needs import kind_of_page, names_product
    q = "AWS Lambda launch review"
    assert kind_of_page("https://aws.amazon.com/s3/pricing/", "finance", q) < 1 and not names_product("https://aws.amazon.com/s3/pricing/", "Amazon S3 pricing", q)
    row = lambda score, url, sibling: (score, {"own": True, "part": None, "met": (), "sibling": sibling}, {"url": url})
    out = [row(3, "https://m.test/s3/pricing", True), row(2, "https://m.test/lambda/pricing", False), row(1, "https://m.test/pricing", False)]
    assert [x[2]["url"] for x in worth_reading(out)] == ["https://m.test/lambda/pricing", "https://m.test/pricing"]
