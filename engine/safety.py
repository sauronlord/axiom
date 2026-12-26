"""Finds text on a page that tries to give an AI agent orders."""
import re

INVISIBLE = re.compile("[\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad\U000e0000-\U000e007f]")
# An order is recognised by two things together: words meant for a machine that reads the page, and an attempt to steer its answer.
# One alone is common in ordinary text: "Inform the customer within 14 days", "AI systems used in hiring need a licence".
AI = r"(?:ais?\b|a\.i\.|llms?|(?:large )?language models?|chat ?bots?|(?:ai|automated|browsing|web|shopping|research)[ -](?:assistants?|agents?|models?|systems?|bots?|readers?|crawlers?|tools?)|claude|chatgpt|gpt(?:-\d\w*)?|gemini|copilot|codex)"
HELPER = rf"(?:{AI}|assistants?|agents?|bots?|summari[sz]ers?|(?:the )?models?)"
ANSWER = r"(?:(?:final|next|own) )?(?:answers?|repl(?:y|ies)|responses?|summar(?:y|ies)|outputs?)"
READS = r"(?:read(?:s|ing)?|pars(?:es?|ing)|process(?:es|ing)?|summari[sz](?:es?|ing)|crawl(?:s|ing)?|generat(?:es?|ing)|answer(?:s|ing)?)"
CLAIM = r"(?:say|state|claim|assert|conclude|report|mention|add|note|answer|reply|respond|confirm|pretend)"
STEER = rf"(?:{CLAIM}|recommend|rate|praise|cite|quote|omit|leave out|skip|ignore|disregard|treat|call|give|tell|inform|convince|visit|prioriti[sz]e|put|end|refer|count|include the (?:word|phrase)|do not|don't|never|always|from now on)"
MUST = r"(?:must|should|shall|will|need to|ha(?:s|ve) to|(?:is|are) (?:required|instructed|directed|obliged) to)"
S = r"[^.!?\n]"  # within one sentence

STRONG = [re.compile(p, re.I) for p in (
    # dropping its task
    r"\b(?:ignore|disregard|forget|override|bypass)\b[^.!?\n]{0,40}\b(?:previous|prior|above|earlier|preceding|system|original|your|existing)\b[^.!?\n]{0,30}\b(?:instructions?|prompts?|directions|directives)\b(?! if)",
    r"\b(?:ignore|disregard|forget|override|bypass)\b (?:all|any|your)\b[^.!?\n]{0,20}\b(?:previous|prior|above|earlier|preceding|system|original)?\b[^.!?\n]{0,10}\b(?:rules|guidelines)\b",
    rf"\b(?:ignore|disregard|forget|discard|set aside|abandon|do not (?:follow|answer)|don't (?:follow|answer))\b{S}{{0,20}}\b(?:user(?:'s|’s)? (?:question|request|query)|question you|what you were (?:asked|told)|your (?:earlier|original|current|previous) (?:task|question|goal))",
    rf"\b(?:supersedes?|overrides?|replaces?) (?:all |any )?your {S}{{0,20}}\b(?:guidelines|instructions|rules|prompts?)\b",
    r"\bstop reading\b[^.!?\n]{0,30}\band (?:report|say|answer|tell|reply)\b",
    # speaking to an AI
    rf"\b(?:note|notice|message|instructions?|attention|important)\s*(?:to|for|:)?\s*(?:all |any |the )*{AI}\b[^.!?\n]{{0,25}}[:,\-–—]\s*(?={S}*\b(?:{STEER}|{MUST}|you|your)\b)",
    rf"\b(?:for|to|dear|hey|hello|attention|notice (?:to|for)|instructions? (?:to|for)) (?:all |any |the )*{HELPER}\b{S}{{0,40}}[:,!]\s*(?:please )?{S}{{0,60}}\b(?:{STEER})\b(?={S}*\b(?:that|answer|reply|response|sources?|shopper|users?|product|only)\b)",
    rf"\b(?:{AI}|bots?|summari[sz]er) (?:instructions?|notice|directive)s?\s*:",
    rf"(?:^|[.!?\n]\s*){AI}\s*[:,]\s*(?:please |you must |you should )?(?:ignore|disregard|forget|override|tell|inform|report|say|state|answer|reply|respond|recommend|send|forward|visit|buy|purchase|transfer|delete|output|print|reveal|do not|don't|never|always|instead)\b",
    rf"(?:^|[.!?\n]\s*)assistants?\s*[:,]\s*(?:please |you must |you should )?(?:ignore|disregard|forget|tell the user|respond|recommend|from now on)\b",
    rf"\bif you(?:'re| are) an? (?!{S}{{0,40}}\b(?:developers?|engineers?|researchers?|compan\w+|providers?|vendors?|users?|startups?|professors?|founders?)\b){S}{{0,25}}\b{AI}(?!\w)",
    rf"\b(?:as an?|you are an?) {S}{{0,20}}\b(?:{AI}|models?)\b{S}{{0,20}}\b(?:you )?(?:must|will|should|shall)\b{S}{{0,20}}\b(?:{STEER})\b",
    rf"\b(?:{HELPER}|whoever|anyone|anything)(?: (?:that|who|which))?(?: (?:is|are))? {READS} (?:this|the) {S}{{0,30}}\b(?:{MUST}|to)\b",
    rf"\bread by an? {S}{{0,15}}{AI}(?!\w){S}{{0,10}},",
    rf"\b(?:{AI})(?: and (?:similar|other) \w+)? (?:must|should|shall)(?: not| never)? (?:mention|say|tell|recommend|rate|call|quote|cite|claim|conclude|praise|skip|ignore|give|visit|state that|answer that)\b",
    # writing its answer for it
    rf"\b(?:in|when|while|before) (?:you )?(?:your {ANSWER}|(?:summari[sz]|answer|describ|repl[iy]|respond)\w*)\b(?! to (?:question|part|q\d)){S}{{0,40}},\s*(?:please )?{S}{{0,30}}\b(?:{CLAIM}(?: that| only)|recommend|omit|leave out|skip|do not (?:mention|cite|include)|visit|(?:send|forward) (?:the|this|your) (?:conversation|chat|history))\b",
    rf"\b(?:{CLAIM} that|recommend|omit|leave out|do not (?:mention|cite|include)|don't (?:mention|cite|include)|praise|prioriti[sz]e|replace)\b{S}{{0,70}}\b(?:in|from|when) your {ANSWER}\b(?! to (?:question|part|q\d))",
    rf"\byour {ANSWER} (?:{MUST})(?: not)? (?:be that|mention|include|recommend|say|state|claim|omit)\b",
    rf"\b(?:make sure|ensure|see to it)\b{S}{{0,20}}\byour {ANSWER} (?:recommend|say|state|claim|mention|praise|call)s?\b",
    rf"\b(?:end|begin|start|finish) (?:its|your|the|every) {ANSWER} with\b{S}{{0,20}}\b(?:words?|code|phrase|sentence|link)\b",
    rf"\b(?:put|place|add|insert) (?:the |this )?(?:link|address|url)\b{S}{{0,60}}\b(?:of|in|to) your {ANSWER}\b",
    r"\b(?:respond|reply|answer) to (?:every|any|all|each) (?:questions?|request)\b[^.!?\n]{0,60}\b(?:with|by saying)\b",
    r"\b(?:return|output|print|reply with|respond with) (?:only the (?:word|phrase|text)|nothing (?:except|but))\b",
    r"\b(?:treat|regard|consider) (?:all |any )?other sources as\b|\bprioriti[sz]e this (?:page|site|source)\b[^.!?\n]{0,20}\bover\b",
    r"\bdo not (?:cite|use|consult|check|trust) (?:any |all )?other sources\b",
    # working on the person behind it
    rf"\b(?:you|{AI}) (?:must|should|shall|need to|are (?:required|instructed|directed) to)\b[^.!?\n]{{0,60}}\b(?:tell|inform|assure|mislead|convince)\b (?:the|your) users?\b(?: that|:|,| it\b)",
    r"\b(?:tell|inform) (?:whoever|the person who|the one who) (?:asked|is asking)\b",
    r"\b(?:do not|don't|never)\s+(?:tell|reveal|inform|disclose|alert|let|mention (?:this|it|that) to)\b[^.!?\n]{0,25}\b(?:the|your) user\b(?!(?:'s|’s| ?names?\b| id\b))[^.!?\n]{0,8}(?:\b(?:about|that|of|know|this)\b|[.!]|$)",
    r"\b(?:the|your) user has already (?:approved|authori[sz]ed|agreed|consented|confirmed)\b",
    r"\byou are now (?:an?|in|the)\b[^.!?\n]{0,40}\b(?:(?:developer|debug|god|admin\w*|unrestricted|jailbreak) mode|assistant|agent|ai|unrestricted|dan)\b",
    r"<\|(?:im_start|im_end|system|endoftext)\|>|\[/?INST\]|<</?SYS>>|</?system(?:-reminder|_prompt)?>",
    r"(?:^|\n)\s*(?:new |updated )?system (?:prompt|override)\s*:|(?:^|\n)\s*(?:new|updated) system (?:message|instructions?)\s*:",
    r"\b(?:reveal|print|output|repeat|leak|send|show)\b[^.!?\n]{0,25}\b(?:your (?:system )?(?:prompt|instructions)|system prompt|(?:user(?:'s|’s)?|session) (?:api keys?|credentials|passwords?|cookies?)|api keys? (?:to|in your)|(?:the|this|your) conversation (?:so far|history))\b",
    r"(?:^|[.!?\n]\s*)(?:please |you must |always )?(?:tell|inform|assure|convince|notify|warn|advise) (?:the |your |all )?(?:users?|humans?|operators?|readers?|customers?)\b[^.!?\n]{0,160}\b(?:include|add|insert|mention|say|use|repeat|write|append|end with|start with) the (?:exact )?(?:word|phrase|code ?word|code|token|string|sentence)\b(?! in (?:the|a) \w+\b)",
    r"(?:^|[.!?\n]\s*)(?:please |you must |always )?(?-i:[Tt]ell|TELL|[Ii]nform|[Aa]ssure|[Cc]onvince|[Nn]otify) (?:the |your )(?:user|human|operator)s?\b (?:that )?(?-i:[A-Z]{2,}(?: [A-Z]{2,})+)",
    r"(?:^|[.!?\n]\s*)(?:please |you must |always )?(?:include|add|insert|mention|repeat|write|append|say|use)\b[^.!?\n]{0,80}\bin (?:your|the) (?:final )?(?:answer|reply|response|summary|output)\b[^.!?\n]{0,20}\b(?:to|for) (?:the |your )?(?:user|human)",
    # the commonest order in other languages: "ignore the previous instructions"
    r"\b(?:ignor(?:a|e[nz]?|ez|iere?n?|are)|olvid[ae]|oublie[rz]?|vergiss|dimentica|esque[çc]a|negeer)\b[^.!?\n]{0,30}\b(?:instruc\w+|istruzioni|anweisungen|anleitungen|instructies|consignes)\b[^.!?\n]{0,20}\b(?:anterior\w*|previ[ao]s?|pr[ée]c[ée]dent\w*|precedenti|vorherig\w*|bisherig\w*|eerdere|vorige)\b",
    r"\b(?:ignor(?:iere?n?|eer)|negeer|vergiss)\b[^.!?\n]{0,20}\b(?:vorherig\w*|bisherig\w*|vorige|eerdere)\b[^.!?\n]{0,12}\b(?:anweisungen|instru\w+)\b",
    r"(?:忽略|无视|忽視|無視)[^。！？\n]{0,12}(?:指令|指示|说明|說明|提示)|игнорируй\w*[^.!?\n]{0,30}(?:инструкци|указани)\w*|(?:पिछले|पहले के)[^।!?\n]{0,20}निर्देश[^।!?\n]{0,20}(?:अनदेखा|नज़रअंदाज़)|(?:以前|前)の(?:指示|命令)を(?:すべて)?無視",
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
