from engine.rank import role_topic
from engine.search import maker
from engine.works import referenced


def urls(q):
    return [h["url"] for h in referenced(q)]


def test_a_citation_leads_to_the_ruling_itself():
    h = referenced("Does Terry v. Ohio, 392 U.S. 1 (1968) allow a frisk?")[0]
    assert h["url"] == "https://static.case.law/us/392/html/0001-01.html" and "Terry v. Ohio, 392 U.S. 1" in h["title"]
    assert urls("Smith v. Jones, 12 F.3d 345") == ["https://static.case.law/f3d/12/html/0345-01.html"]
    assert urls("99 F. Supp. 2d 7") == ["https://static.case.law/f-supp-2d/99/html/0007-01.html"]


def test_standards_and_papers():
    assert urls("RFC 9110 idempotent methods") == ["https://www.rfc-editor.org/rfc/rfc9110.html"]
    assert urls("arXiv:1512.03385 top-5 error") == ["https://arxiv.org/abs/1512.03385"]


def test_ordinary_questions_name_no_work():
    for q in ("population of Iceland", "is 20 US dollars enough", "how many of the 50 U.S. states", "best 3 job queues in 2026", "what is a mobile kitchen"):
        assert urls(q) == []


def test_role_topics_and_makers():
    assert "pric" in role_topic("finance") and "limit" in role_topic("backend engineer") and role_topic("astronaut") is None and role_topic(None) is None
    assert maker("https://docs.github.com/en/actions", "GitHub Actions") and not maker("https://github.example.com/x", "GitHub Actions")
