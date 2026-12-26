"""Does /find put the right page first? Live web: python bench/sources.py [holdout] [-v]

Two kinds of question: one product asked about by three roles, and a named work that many other pages quote.
None of these come from the hackathon's practice tasks. Search replies are kept in a temp folder so reruns
compare ranking, not search luck; delete it for a fresh run.
"""
import asyncio, hashlib, json, os, pickle, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine.search as search
from engine.fetch import Fetcher

PRICE, LIMITS, SAFE = r"pric|billing|cost", r"limit|quota|config|reference|runtime|memory", r"secur|trust|isolat|complian|encrypt"
TUNE = [("AWS Lambda", "finance", PRICE), ("AWS Lambda", "engineering", LIMITS), ("AWS Lambda", "security", SAFE),
        ("GitHub Actions", "finance", PRICE), ("GitHub Actions", "software engineer", LIMITS), ("GitHub Actions", "security", SAFE),
        ("Terry v. Ohio 392 U.S. 1 reasonable suspicion stop and frisk", None, r"(?=.*terry)(?=.*ohio|.*392)(?!.*wiki)(?=.*(case\.law|justia|cornell|courtlistener|oyez|loc\.gov|findlaw|casetext|supremecourt|casemine|vlex))"),
        ("Daubert v. Merrell Dow Pharmaceuticals 509 U.S. 579 expert testimony standard", None, r"(?=.*daubert|.*509)(?!.*wiki)(?=.*(case\.law|justia|cornell|courtlistener|oyez|loc\.gov|findlaw|casetext|supremecourt|casemine|vlex))"),
        ("RFC 9110 definition of idempotent methods", None, r"rfc-?9110|ietf|httpwg"),
        ("\"Attention Is All You Need\" BLEU score English to German", None, r"1706\.03762|neurips|nips")]
HOLDOUT = [("Vercel Pro plan", "accountant", PRICE), ("Vercel Pro plan", "backend developer", LIMITS), ("Vercel Pro plan", "compliance officer", SAFE),
           ("Supabase", "budget owner", PRICE), ("Supabase", "platform engineer", LIMITS), ("Supabase", "security auditor", SAFE),
           ("Katz v. United States 389 U.S. 347 expectation of privacy", None, r"(?=.*katz|.*389)(?!.*wiki)(?=.*(case\.law|justia|cornell|courtlistener|oyez|loc\.gov|findlaw|casetext|supremecourt|casemine|vlex))"),
           ("Strickland v. Washington 466 U.S. 668 deficient performance prejudice", None, r"(?=.*strickland|.*466)(?!.*wiki)(?=.*(case\.law|justia|cornell|courtlistener|oyez|loc\.gov|findlaw|casetext|supremecourt|casemine|vlex))"),
           ("RFC 8446 zero round trip time resumption replay", None, r"rfc-?8446|ietf"),
           ("\"Adam: A Method for Stochastic Optimization\" default learning rate", None, r"1412\.6980")]
KEEP = os.path.expanduser("~/.cache/axiom-search")  # not the temporary folder, which a restart empties: searches cost credits


def remember(provider):
    async def get(client, query, days):
        path = os.path.join(KEEP, hashlib.sha256(f"{provider.__name__}{query}{days}".encode()).hexdigest()[:20])
        if not os.path.exists(path):
            hits = await provider(client, query, days)
            os.makedirs(KEEP, exist_ok=True)
            json.dump(hits, open(path, "w"))
        return json.load(open(path))
    get.__name__ = provider.__name__
    return get


def keeping():
    """A fetcher that keeps every public page it reads, so that reruns are quick and do not ask the same sites again and again."""
    f = Fetcher()
    plain, lock = f.raw, asyncio.Semaphore(12)

    async def raw(url, account=None, method="GET", data=None, jar=None, until=None, job=None):
        path = os.path.join(KEEP, "page-" + hashlib.sha256(url.encode()).hexdigest()[:24])
        if account or method != "GET" or not url.startswith("https://"):
            return await plain(url, account, method, data, jar, until, job)
        if not os.path.exists(path):
            async with lock:
                got = await plain(url, until=until, job=job)
            if got[1] >= 400 and got[1] not in (403, 404, 410) or job and job.get("cut"):
                return got
            os.makedirs(KEEP, exist_ok=True)
            with open(path, "wb") as out:
                pickle.dump(got, out)
        with open(path, "rb") as kept:
            return pickle.load(kept)  # written by the lines above
    f.raw = raw
    return f


async def main(cases, verbose):
    search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    f, room = keeping(), asyncio.Semaphore(3)

    async def one(q, role, want):
        async with room:
            r = await search.find(f, q, role)
        ok = [bool(re.search(want, x["url"], re.I)) for x in r]
        return q, role, ok.index(True) + 1 if True in ok else 0, r
    rows = await asyncio.gather(*(one(*c) for c in cases))
    for q, role, place, r in rows:
        print(place or "-", "|", q[:46], "|", role or "", "|", r[0]["url"][:95] if r else "nothing")
        if verbose:
            for x in r[:6]:
                print("       ", x["trust"], x["url"][:90], "|", x["title"][:60])
    print(f"right page first: {sum(r[2] == 1 for r in rows)} of {len(rows)}, in the top three: {sum(0 < r[2] <= 3 for r in rows)}")
    await f.close()

if __name__ == "__main__":  # the engine starts helper processes, which import this file again
    asyncio.run(main(HOLDOUT if "holdout" in sys.argv else TUNE, "-v" in sys.argv))
