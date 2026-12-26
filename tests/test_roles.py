"""One site's own search, asked on behalf of a role."""
import asyncio

import engine.search as search
from engine.page import parse_html

BASE = "https://notes.example.org/"
PAGES = {
    "buy": ("Passage 5", "Your quest for a mobile clinic that suits you is met with our dedicated support from first idea to delivery. Mobile clinics come in many colours."),
    "price": ("Passage 4", "The cost of a mobile clinic depends on whether you choose a new or a used vehicle and on how you fit out the mobile clinic."),
    "what": ("Passage 1", "A mobile clinic is a vehicle fitted out so that nurses and doctors can treat patients where they live."),
    "flood": ("Passage 2", "After a flood or earthquake, mobile clinics are among the first relief services: they treat the injured while hospitals are closed by the disaster."),
    "school": ("Passage 3", "Mobile clinics visit schools to give pupils eye tests and vaccinations, so that no lesson has to be missed."),
    "dog": ("Passage 9", "Dog food with chicken costs $45.14."),
}
ANSWERS = {"flood": ("disaster", "relief", "flood"), "school": ("school", "pupils")}


class Site:
    async def page(self, url, account=None):
        title, text = PAGES[url.rsplit("/", 1)[1]]
        return parse_html(f"<html><head><title>{title} | Notes</title></head><body><h1>{title}</h1><p>{text}</p></body></html>", url)
    client, interim = None, {}

    @staticmethod
    def key(url, account):
        return url


def ask(monkeypatch, role, query="what is a mobile clinic"):
    async def site_search(fetcher, search_url, q, account):
        """Like many small sites: every word has to be on the page, or it falls back to the general pages."""
        said = q.lower().split()
        narrow = [n for n, need in ANSWERS.items() if len(said) <= 4 and set(said) & set(need)]
        return [{"url": BASE + n, "title": PAGES[n][0], "snippet": ""} for n in narrow or ("buy", "price", "what", "dog")]
    monkeypatch.setattr(search, "site_search", site_search)
    return [r["url"].rsplit("/", 1)[1] for r in asyncio.run(search.find(Site(), query, role=role, search_url=BASE + "search?q="))]


def test_the_passage_for_a_role_is_found_and_comes_before_general_advice(monkeypatch):
    got = ask(monkeypatch, "disaster relief coordinator")
    assert got[0] == "flood" and "school" not in got
    assert ask(monkeypatch, "nurse at a primary school")[0] == "school"


def test_without_a_role_the_general_explanation_leads(monkeypatch):
    got = ask(monkeypatch, None)
    assert "flood" not in got and got.index("what") < got.index("dog")


def test_a_measured_comparison_is_trusted_more_than_a_ranked_list():
    from engine.rank import trust
    listed = parse_html("<html><head><title>The 10 best job runners, ranked</title></head><body><p>Each is based on a real test by our team. Zorq is fast.</p></body></html>", BASE + "a")
    measured = parse_html("<html><head><title>I ran five job runners for a month</title></head><body><p>I counted every job that was accepted and never finished. I kept Plainq.</p></body></html>", BASE + "b")
    assert trust(measured) > trust(listed) + .1


def test_a_two_letter_folder_is_a_language_only_when_it_can_be_one():
    for path in ("run/latest/dg/limits.html", "run/latest/ug/", "docs/db/limits", "ai/pricing", "products/ai/x", "us/pricing", "docs/ml/limits", "js/api", "go/doc", "en-us/run", "en/run", "docs/io/limits"):
        assert not search.foreign(BASE + path), path
    for path in ("es/pricing", "ja/docs/x", "docs/fr/limits", "docs/pt-br/limits", "zh_cn/run", "docs/zh-hans/x", "it/pricing", "id/docs", "es-419/x", "docs?hl=de"):
        assert search.foreign(BASE + path), path


def test_a_country_folder_is_not_a_language():
    from engine.search import foreign
    assert not any(foreign(f"https://x.example{p}") for p in ("/uk/pricing/", "/ca/pricing", "/lambda/latest/dg/limits.html", "/us/plans", "/docs/ai/x", "/db/limits"))
    assert all(foreign(f"https://x.example{p}") for p in ("/uk-ua/pricing", "/de/pricing", "/docs/pt-br/limits", "/zh_cn/x"))
