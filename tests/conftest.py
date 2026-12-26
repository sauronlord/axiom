import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Tests never leave this machine, so the lookups in public archives find nothing."""
    import engine.search as s

    async def none(*_):
        return []
    monkeypatch.setattr(s, "filings", none)
    monkeypatch.setattr(s, "encyclopedia", lambda query: [])
