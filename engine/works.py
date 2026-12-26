"""Named works: when a question gives a document's formal reference, go to the document itself.

Search engines tend to return pages that quote a ruling, standard or paper. These archives hold the original.
"""
import re
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

# Reporter names as people write them -> folder at static.case.law (Harvard's Caselaw Access Project)
REPORTERS = [(r"U\.? ?S\.?", "us"), (r"S\. ?Ct\.?", "s-ct"), (r"F\. ?2d", "f2d"), (r"F\. ?3d", "f3d"),
             (r"F\. ?Supp\. ?3d", "f-supp-3d"), (r"F\. ?Supp\. ?2d", "f-supp-2d"), (r"F\. ?Supp\.?", "f-supp")]
CITE = [(re.compile(rf"\b(\d{{1,4}}) {pat} (\d{{1,4}})\b(?! ?(?:dollars|million|billion))"), slug) for pat, slug in REPORTERS]
CASE = re.compile(r"((?:[A-Z][\w.'&\-]*,? ){1,6}v\.? (?:[A-Z][\w.'&\-]*,? ?){1,6})")
RFC = re.compile(r"\bRFC[ \-]?(\d{1,5})\b", re.I)
ARXIV = re.compile(r"\barXiv[: ]*(\d{4}\.\d{4,5})\b", re.I)
QUOTED = re.compile(r"[\"“]([^\"“”]{12,200})[\"”]")


def referenced(query):
    """Documents the question names by a formal reference: [{url, title, snippet, original}]"""
    out = []
    for rx, slug in CITE:
        for m in rx.finditer(query):
            name = CASE.search(query[:m.start()])
            title = f"{name[1].strip(' ,')}, {m[0]}" if name else m[0]
            out.append((f"https://static.case.law/{slug}/{m[1]}/html/{int(m[2]):04d}-01.html", title))
    out += [(f"https://www.rfc-editor.org/rfc/rfc{int(m[1])}.html", f"RFC {m[1]}") for m in RFC.finditer(query)]
    out += [(f"https://arxiv.org/abs/{m[1]}", f"arXiv {m[1]}") for m in ARXIV.finditer(query)]
    return [{"url": u, "title": t, "snippet": "", "original": True} for u, t in dict(out).items()][:4]


async def titled(client, query):
    """A paper named by its exact title in quotes, from arXiv."""
    flat = lambda t: re.sub(r"\W+", " ", t.lower()).strip()
    m = QUOTED.search(query)
    if not m or len(m[1].split()) < 3:
        return []
    r = await client.get(f"https://export.arxiv.org/api/query?max_results=5&search_query=ti:%22{quote_plus(flat(m[1]))}%22", timeout=5)
    r.raise_for_status()
    for e in BeautifulSoup(r.text, "xml").find_all("entry"):
        if e.title and e.id and flat(e.title.text) == flat(m[1]):
            paper = re.sub(r"v\d+$", "", e.id.text.strip().split("/abs/")[-1])
            return [{"url": f"https://arxiv.org/pdf/{paper}", "title": " ".join(e.title.text.split()), "snippet": e.summary.text if e.summary else "", "original": True}]
    return []
