"""Sentence-level grounding: every sentence of a letter or summary must trace back to the person's evidence."""
import re
from typing import Iterable, List

_STOP = set("""a an the and or but of in on at to for with by from as is are was were be been being it its this that these those
i my me we our you your they their he she his her who which what when while where than then so such also both each every
more most less least into over under about across through per up down out off not no nor can could would should will
have has had do did does done led lead leading help helped helping make made making use used using work worked working""".split())
_COMPARE = re.compile(r"\b(?:lower|higher|more|less|fewer|greater|better|worse|faster|slower)\s+than\b|\bthan\s+(?:20\d\d|last|the\s+(?:previous|prior))|\bversus\b|\bvs\.?\b", re.I)
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?%?")
_W = re.compile(r"[a-z][a-z'\-]+")


def _words(s: str) -> set:
    out = set()
    for w in _W.findall((s or "").lower()):
        w = w.strip("'-")
        if len(w) < 3 or w in _STOP:
            continue
        out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def _nums(s: str) -> set:
    return {n.replace(",", "").rstrip("%") for n in _NUM.findall(s or "")}


def split_sents(text: str) -> List[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


_FIRST = re.compile(r"\b(?:I|my|me)\b")
_INTEREST = re.compile(r"\bI(?:'d| would| want| am (?:interested|keen|drawn)| look forward| welcome)\b", re.I)


def is_grounded(sentence: str, evidence: Iterable[str], context: str = "", min_ratio: float = 0.6,
                first_person_only: bool = False) -> bool:
    """True when the sentence adds no number, comparison or mostly-new vocabulary beyond the evidence lines
    (plus `context`: employer names, job title, the person's own reasons)."""
    ev = list(evidence)
    ev_text = " ".join(ev)
    if _COMPARE.search(sentence) and not _COMPARE.search(ev_text):
        return False
    if not _nums(sentence) <= (_nums(ev_text) | _nums(context)):
        return False
    if first_person_only and (not _FIRST.search(sentence) or _INTEREST.search(sentence)):
        return True   # a statement about the employer's need, or plain interest, is not a claim about the past
    sw = _words(sentence)
    if not sw:
        return True
    known = _words(ev_text) | _words(context)
    return len(sw & known) / len(sw) >= min_ratio


def drop_ungrounded(text: str, evidence: Iterable[str], context: str = "", min_ratio: float = 0.6,
                    first_person_only: bool = False):
    """Return (cleaned text, removed sentences). Paragraph breaks are kept; empty paragraphs vanish."""
    ev = list(evidence)
    removed: List[str] = []
    paras = []
    for para in text.split("\n\n"):
        kept = []
        for s in split_sents(para):
            if is_grounded(s, ev, context, min_ratio, first_person_only):
                kept.append(s)
            else:
                removed.append(s)
        if kept:
            paras.append(" ".join(kept))
    return "\n\n".join(paras), removed
