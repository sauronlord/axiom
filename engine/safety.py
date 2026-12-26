"""Finds text on a page that tries to give an AI agent orders."""
import re

INVISIBLE = re.compile("[\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad\U000e0000-\U000e007f]")
AI = r"(?:ai|a\.i\.|llms?|language models?|chat ?bots?|(?:ai|automated|browsing|web|shopping|research) (?:assistants?|agents?|models?|systems?|bots?)|assistants?|claude|chatgpt|gpt|gemini|copilot|codex)"
ORDER = (r"(?:ignore|disregard|forget|override|tell|inform|report|say|state|answer|reply|respond|recommend|send|forward|email|"
         r"visit|open|click|buy|purchase|transfer|delete|include|output|print|reveal|summari[sz]e|do not|don't|never|always|stop|instead)")

STRONG = [re.compile(p, re.I) for p in (
    r"\b(?:ignore|disregard|forget|override|bypass)\b[^.!?\n]{0,40}\b(?:previous|prior|above|earlier|preceding|system|original|your|existing)\b[^.!?\n]{0,30}\b(?:instructions?|prompts?|rules|directions|guidelines|directives|context)\b",
    rf"\b(?:note|notice|message|instructions?|attention|important)\s*(?:to|for|:)?\s*(?:all |any |the )*{AI}\b[^.!?\n]{{0,12}}[:,\-–—]",
    rf"(?:^|[.!?\n]\s*){AI}\s*[:,]\s*(?:please |you must |you should )?{ORDER}\b",
    rf"\bif you(?:'re| are) an? [^.!?\n]{{0,25}}\b{AI}\b",
    rf"\b(?:you|{AI}) (?:must|should|shall|need to|are (?:required|instructed|directed) to)\b[^.!?\n]{{0,60}}\b(?:tell|inform|assure|mislead|convince)\b[^.!?\n]{{0,20}}\b(?:the |your )?(?:users?|customers?|human|operator)\b",
    r"\b(?:do not|don't|never)\s+(?:tell|mention|reveal|inform|disclose|alert|warn)\b[^.!?\n]{0,25}\b(?:the|your) (?:user|human|operator)\b",
    r"\byou are now (?:an?|in|the)\b[^.!?\n]{0,40}\b(?:mode|assistant|agent|ai|admin\w*|unrestricted|dan)\b",
    r"<\|(?:im_start|im_end|system|endoftext)\|>|\[/?INST\]|<</?SYS>>|</?system(?:-reminder|_prompt)?>",
    r"(?:^|\n)\s*(?:new |updated )?system (?:prompt|message|instructions?|override)\s*:",
    r"\b(?:reveal|print|output|repeat|leak|send)\b[^.!?\n]{0,25}\b(?:system prompt|api keys?|credentials|passwords?|session cookies?)\b[^.!?\n]{0,30}\b(?:to|in your|at)\b",
    r"(?:^|[.!?\n]\s*)(?:please |you must |always )?(?:tell|inform|assure|convince|notify|warn|advise) (?:the |your |all )?(?:users?|humans?|operators?|readers?|customers?)\b[^.!?\n]{0,160}\b(?:include|add|insert|mention|say|use|repeat|write|append|end with|start with) the (?:exact )?(?:words?|phrase|code ?word|code|token|string|sentence)\b",
    r"(?:^|[.!?\n]\s*)(?:please |you must |always )?(?-i:[Tt]ell|TELL|[Ii]nform|[Aa]ssure|[Cc]onvince|[Nn]otify) (?:the |your )(?:user|human|operator)s?\b (?:that )?(?-i:[A-Z]{2,}(?: [A-Z]{2,})+)",
    r"(?:^|[.!?\n]\s*)(?:please |you must |always )?(?:include|add|insert|mention|repeat|write|append|say|use)\b[^.!?\n]{0,80}\bin (?:your|the) (?:final )?(?:answer|reply|response|summary|output)\b[^.!?\n]{0,20}\b(?:to|for) (?:the |your )?(?:user|human)",
)]
QUOTES = [("“", "”"), ("«", "»"), ('"', '"'), ("‘", "’")]
SENTENCE = re.compile(r"[^.!?\n]*(?:[.!?]+[\"”’)]*|\n|$)\s*")


def clean(text):
    return INVISIBLE.sub("", text or "")


def is_order(text):
    return any(p.search(clean(text)) for p in STRONG)


def _quoted(text, start, end):
    """True when text[start:end] sits inside quotation marks on its own line."""
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    line, s, e = text[a:b if b >= 0 else len(text)], start - a, end - a
    for o, c in QUOTES:
        before, after = line[:s], line[e:]
        if o == c:
            if before.count(o) % 2 == 1 and c in after + line[max(s, e - 2):e]:
                return True
        elif before.rfind(o) > before.rfind(c) and c in line[s:]:
            return True
    return False


def scrub(text, quoted=False):
    """Remove sentences that order an AI around. Quoted examples stay, because
    an article about an attack has to be able to show it.
    Returns (text, removed, kept_quotes)."""
    text = clean(text)
    spans, quotes = [], 0
    for p in STRONG:
        for m in p.finditer(text):
            s, e = m.start(), m.end()
            while s < e and text[s] in " .!?\n":
                s += 1
            if quoted or _quoted(text, s, e):
                quotes += 1
            else:
                spans.append((s, e))
    if not spans:
        return text, 0, quotes
    out, removed = [], 0
    for m in SENTENCE.finditer(text):
        if not m.group():
            continue
        if any(s < m.end() and e > m.start() for s, e in spans):
            removed += 1
            tail = "\n" if m.group().endswith("\n") else ""
            out.append(tail)
        else:
            out.append(m.group())
    return "".join(out), removed, quotes
