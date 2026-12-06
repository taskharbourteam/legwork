# Spec: src/groundwork/verify.py — code checks on every model result (no model calls here)

```python
BANNED_PHRASES: list[str] = [
  "spearheaded", "spearheading", "leveraged", "leveraging", "orchestrated", "passionate",
  "dynamic", "synergy", "synergies", "results-driven", "go-getter", "proven track record",
  "team player", "hit the ground running", "fast-paced environment", "excited to apply",
  "thrilled", "aligns perfectly", "perfect fit", "i am writing to", "delve", "tapestry",
  "seamless", "seamlessly", "cutting-edge", "best-in-class", "world-class", "game-changer",
  "utilize", "utilized", "think outside the box", "detail-oriented", "self-starter",
  "wealth of experience", "testament to", "in today's", "ever-evolving", "unwavering",
]
NUM_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s*%?\+?")
LIGATURES = "ﬀﬁﬂﬃﬄﬅﬆ"
```

Functions:
- `normalize_number(token: str) -> str` — strip spaces, commas, a trailing "+", a leading "$";
  keep a trailing "%"; strip trailing ".0". "4,000+" -> "4000"; "75 %" -> "75%"; "$1,200" -> "1200".
- `numbers_in(text: str) -> set[str]` — normalized numbers found by NUM_RE. Ignore 4-digit years
  1950-2099 when they are not followed by "%". Ignore single-digit numbers 0-9 that are not
  followed by "%" (they are usually ordinal words like "1:1" or counts written by style).
- `has_term(text: str, term: str) -> bool` — case-insensitive whole-word/phrase match using
  `re.search(r"(?<![\w])" + re.escape(term.lower()) + r"(?![\w])", text.lower())`. Empty term -> False.
- `find_banned(text: str, extra: list[str] | None = None) -> list[str]` — every phrase from
  BANNED_PHRASES + extra that `has_term` finds, in list order, no duplicates.
- `count_words(text: str) -> int` — `len(re.findall(r"[A-Za-z0-9][\w'’\-]*", text))`.
- `split_sentences(text: str) -> list[str]` — split on `(?<=[.!?])\s+`, drop empties.

- `verify_plan(plan: TailorPlan, ev: EvidenceFile) -> tuple[TailorPlan, list[str]]`
  Returns a NEW plan (deep copy) plus plain-English notes for the user. Rules:
  1. Roles: keep only role_ids that are confirmed roles in `ev` (note "Dropped unknown role <id>").
  2. Bullets: keep only bullet_ids that are confirmed bullets belonging to that role (note on drop).
     Duplicate bullet ids within the plan are dropped after the first.
  3. For each kept bullet, compare `choice.text` with the original bullet text. Revert
     `choice.text` to the original wording when ANY of:
     - `numbers_in(new) - numbers_in(original)` is not empty  (note: "Kept original wording for
       <bullet_id>: a number changed")
     - a `never_claim` term is in the new text but not in the original (note mentions the term)
     - `find_banned(new, ev.voice.banned_words)` finds something that is not also in the original
     - the new text is empty or longer than 45 words.
  4. Headline and summary: remove every sentence of the summary that contains a number not
     present in `numbers_in(ev.corpus())`, a never_claim term, or a banned phrase (note each).
     Same test for the headline; a failing headline becomes `ev.headline`.
  5. Skills: drop skills that match a never_claim term (either contains the other, case-insensitive),
     and drop skills whose lowercase text does not appear anywhere in `ev.corpus()` (note:
     "Left out skill '<s>': not in your evidence"). Remove case-insensitive duplicates. Keep max 12.
  6. lead_bullet_id must be one of the kept bullet ids, else "".
- `verify_letter(text: str, ev: EvidenceFile) -> list[str]` — issue notes (empty list = clean):
  numbers not in `numbers_in(ev.corpus())`, never_claim terms present, banned phrases present
  (including ev.voice.banned_words), word count over 250, and any ligature character.

Imports: `from groundwork.models import EvidenceFile, TailorPlan`. Use `plan.model_copy(deep=True)`.
