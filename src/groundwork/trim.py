import re

_TAIL = re.compile(r"[,;]\s*(?:showing|demonstrating|enabling|sustaining|ensuring|resulting in|allowing|positioning me)\b[^.!?]*", re.I)
_SPLIT = re.compile(r"(?<=[.!?])\s+")
_BOUND = re.compile(r",\s+|;\s+|\s+and\s+", re.I)


def _flex(phrase: str) -> re.Pattern:
    return re.compile(r"\s+".join(re.escape(w) for w in phrase.split()), re.I)


def _drop_clause(sentence: str, phrase: str) -> str:
    m = _flex(phrase).search(sentence)
    if not m:
        return sentence
    end_punct = sentence[-1] if sentence[-1] in ".!?" else ""
    body = sentence[:-1] if end_punct else sentence
    bounds = [(b.start(), b.end()) for b in _BOUND.finditer(body)]
    start = max([b[0] for b in bounds if b[1] <= m.start()], default=0)
    stop = min([b[0] for b in bounds if b[0] >= m.end()], default=len(body))
    kept = (body[:start] + body[stop:]).strip()
    if start == 0 and stop < len(body):   # clause was first: drop its trailing joiner
        kept = re.sub(r"^(?:,|;|and)\s+", "", body[stop:].strip(), flags=re.I)
        kept = kept[:1].upper() + kept[1:]
    return (kept + end_punct) if kept else ""


def trim_unsupported(letter: str, phrases: list[str]) -> str:
    """Remove clauses a fact-checker flagged, plus stock benefit tails, keeping the paragraph structure."""
    out = []
    for para in letter.split("\n\n"):
        sents = []
        for s in _SPLIT.split(para.strip()):
            if not s:
                continue
            s = _TAIL.sub("", s).rstrip()
            if s and s[-1] not in ".!?":
                s += "."
            for ph in phrases:
                if ph.strip() and _flex(ph.strip()).search(s):
                    s = _drop_clause(s, ph.strip())
            s = re.sub(r"\s+", " ", s).replace(" ,", ",").replace(" .", ".").strip()
            if len(s.rstrip(".!?").split()) >= 4:
                sents.append(s)
        if sents:
            out.append(" ".join(sents))
    return "\n\n".join(out)
