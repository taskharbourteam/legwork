# Spec: src/groundwork/verdict.py — lane check and fit verdict (pure code, no model calls)

```python
def years_for_roles(ev: EvidenceFile, role_ids: set[str] | None = None, today: date | None = None) -> float
```
Total years covered by confirmed roles (all confirmed roles when role_ids is None, else only those
ids). Overlapping months count once: build a set of (year, month) for every month each role
covers (use models.parse_ym; year-only start = January, year-only end = December, empty end =
today), return round(len(months) / 12, 1). Roles without a parseable start are skipped.

```python
def check_lane(posting: Posting, prefs: Preferences) -> tuple[bool, str | None]
```
A lane matches when any of its keywords appears (verify.has_term) in the posting title, or when
at least two of its keywords appear in posting.summary + key_terms + requirement texts joined.
Return (True, lane.name) for the first matching lane, else (False, None). No lanes -> (True, None).

```python
def find_knockouts(posting: Posting, ev: EvidenceFile) -> list[str]
```
For every BASIC requirement whose text contains (verify.has_term) any `ev.never_claim` term or any
`ev.preferences.dealbreakers` term, add "<requirement text> (on your never-claim list: <term>)"
or "(dealbreaker: <term>)". No duplicates.

```python
def grade(posting: Posting, matches: list[RequirementMatch], ev: EvidenceFile, today: date | None = None) -> tuple[Verdict, list[RequirementMatch]]
```
1. Build a dict of matches by requirement_id. For every requirement without a match, add an empty one.
2. For each match: keep only evidence_ids that exist in ev (ev.find) AND are confirmed (status ==
   "confirmed"; for a bullet its role must also be confirmed). `met = bool(evidence_ids)`.
3. Years rule: if the requirement has `years` and category in ("experience", "other"): collect the role
   ids behind its evidence (a role id itself, or the role containing a bullet id). If none, use all
   confirmed roles. met only if evidence exists AND years_for_roles(ev, those ids) >= years; when
   the years are short set note to "Shows X years; asks for Y".
4. Count basic_met/basic_total and preferred_met/preferred_total.
5. knockouts = find_knockouts(...). gaps = texts of unmet basic requirements, then unmet preferred
   ones prefixed "(preferred) ".
6. Grade:
   - "knockout" if knockouts.
   - else "long-shot" if basic_total and basic_met / basic_total < 0.5, or an unmet basic
     requirement has category "education" or "credential" and its text does not contain
     "equivalent" or "or experience" (case-insensitive).
   - else "strong" if basic_met == basic_total and (preferred_total == 0 or preferred_met * 2 >= preferred_total).
   - else "stretch".
7. label: {"strong": "Strong fit", "stretch": "Normal stretch", "long-shot": "Long shot",
   "knockout": "Knockout"}.
8. reasons (plain English, 2-5 items), e.g. "Meets 6 of 7 must-haves", "Meets 2 of 4 nice-to-haves",
   "Your confirmed roles cover 20.4 years", "Outside your target lanes" when not in lane,
   "Posting says AI screens applicants" when posting.ai_screening_disclosed.
9. years_total = years_for_roles(ev). in_lane/lane from check_lane.
Return (verdict, cleaned_matches).

Imports: `from groundwork.models import ...` and `from groundwork.verify import has_term`.
