"""A deployed server answers to its own name and to no other."""
from fastapi.testclient import TestClient
import server


def code(host, **headers):
    return TestClient(server.app, base_url="http://" + host).get("/demo", headers=headers).status_code


def test_at_home_only_this_computer(monkeypatch):
    monkeypatch.delenv("RENDER_EXTERNAL_HOSTNAME", raising=False)
    monkeypatch.delenv("AXIOM_PUBLIC_HOST", raising=False)
    assert code("127.0.0.1:8787") == 200 and code("axiom.example") != 200


def test_deployed_it_answers_to_its_own_name(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "axiom-x1.onrender.com")
    monkeypatch.setenv("AXIOM_PUBLIC_HOST", "axiom.example, www.axiom.example")
    assert code("axiom-x1.onrender.com") == code("www.axiom.example") == code("localhost:8787") == 200
    assert code("axiom-x1.onrender.com", origin="https://axiom-x1.onrender.com") == 200
    assert code("evil.example") != 200 and code("axiom-x1.onrender.com", origin="https://evil.example") != 200
    assert code("axiom-x1.onrender.com.evil.example") != 200


def test_the_bare_address_opens_the_demo():
    r = TestClient(server.app, base_url="http://127.0.0.1").get("/")
    assert r.status_code == 200 and r.url.path == "/demo"
