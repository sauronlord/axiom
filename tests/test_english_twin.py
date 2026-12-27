"""A maker's announcement that search knows only in translation is read in English."""
import asyncio
from engine import search


def test_where_the_english_version_is():
    assert search.in_english("http://www.ruby-lang.org/zh_cn/news/2024/x/") == "http://www.ruby-lang.org/en/news/2024/x/"
    assert search.in_english("https://a.test/docs/pt-br/new") == "https://a.test/docs/en/new"
    assert search.in_english("https://a.test/en/news/x") is None and search.in_english("https://a.test/news/x") is None


def test_an_announcement_found_only_in_translation(monkeypatch):
    async def known(client, query):
        return "Quill", "quill-lang.org", [("3.4", "2024-12-25")]

    async def web(client, query, days, tell=None):
        return [{"url": "https://quill-lang.org/zh_cn/news/quill-3-4-released/", "title": "Quill 3.4 发布", "snippet": "已发布"}, {"url": "https://blog.test/zh_cn/quill-3-4", "title": "Quill 3.4", "snippet": ""}]
    monkeypatch.setattr(search, "releases", known)
    monkeypatch.setattr(search, "web_search", web)
    got = asyncio.run(search.announcements(None, "newest Quill series"))
    assert [h["url"] for h in got] == ["https://quill-lang.org/en/news/quill-3-4-released/"] and got[0]["release"] == ("3.4", "2024-12-25")
