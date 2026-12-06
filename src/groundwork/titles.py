import re

_NOISE = ["full time", "full-time", "part time", "part-time", "ft", "pt", "permanent", "temporary", "contract", "casual",
          "seasonal", "remote", "hybrid", "bilingual", "immediate", "urgent", "now hiring", "nb", "new brunswick",
          "moncton", "dieppe", "riverview", "m/f", "f/m", "h/f"]
_NOISE_RE = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(n) for n in sorted(_NOISE, key=len, reverse=True)) + r")(?![a-z0-9])")
_LEVEL = {"assistant", "senior", "junior", "associate", "deputy", "regional", "district", "director", "lead", "head", "vice",
          "manager", "supervisor", "coordinator", "specialist", "assistant"}
_CO_NOISE = {"inc", "ltd", "limited", "corp", "corporation", "canada", "the", "co", "company"}


def norm_title(title: str) -> str:
    t = re.sub(r"[\(\[].*?[\)\]]", " ", (title or "").lower())
    t = _NOISE_RE.sub(" ", t)
    t = re.sub(r"\b\w*\d{4,}\w*\b", " ", t)
    t = re.sub(r"[^a-z0-9+#&' ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _co(name: str) -> str:
    return " ".join(w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in _CO_NOISE)


def same_job(title_a: str, company_a: str, title_b: str, company_b: str) -> bool:
    if not _co(company_a) or _co(company_a) != _co(company_b):
        return False
    a, b = norm_title(title_a), norm_title(title_b)
    if not a or not b:
        return False
    if a == b:
        return True
    wa, wb = set(a.split()), set(b.split())
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    # Conservative: a missed duplicate is a nuisance, a false one hides a real job.
    return len(small) >= 3 and small < big and len(big - small) == 1 and not ((big - small) & _LEVEL)
