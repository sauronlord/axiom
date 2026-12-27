"""Asks a running server a few real things: python tests/smoke.py http://127.0.0.1:8787"""
import json, sys, time, urllib.error, urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8787"


def ask(path, **body):
    data = json.dumps({"contract": "agent-search/1", **body}).encode() if body else None
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data, {"content-type": "application/json"}), timeout=60) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


for _ in range(300):
    try:
        ask("/demo")
        break
    except OSError:
        time.sleep(1)
status, page = ask("/demo")
assert status == 200 and "<html" in page
_, r = ask("/inspect", url="https://www.rfc-editor.org/rfc/rfc9110.html", query="idempotent methods")
first = json.loads(r)["outline"][0]
_, r = ask("/open", url="https://www.rfc-editor.org/rfc/rfc9110.html", slice_id=first["slice_id"])
assert "idempotent" in json.loads(r)["content"]
for bad in ("http://127.0.0.1:1/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.1/", "http://[::1]/", "file:///etc/passwd"):
    _, r = ask("/inspect", url=bad, query="x")
    assert json.loads(r)["error"]["code"] in ("blocked", "unsupported"), (bad, r)
status, r = ask("/find", query="height of the Eiffel Tower")
r = json.loads(r)
print("search:", [x["url"] for x in r.get("results", [])][:3] or r.get("error"))
print("Everything asked was answered.")
