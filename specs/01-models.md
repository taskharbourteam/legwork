# Spec: src/groundwork/models.py — the shared data contract

All Pydantic v2 models. Every other module imports from here. Use
`from pydantic import BaseModel, Field` and `typing.Literal`. Every list/dict
field uses `Field(default_factory=list)` / `dict`. Keep field names EXACTLY as written.

## Type aliases
- `Status = Literal["confirmed", "needs-check", "retired"]`
- `Grade = Literal["strong", "stretch", "long-shot", "knockout"]`
- `TrackStatus = Literal["drafted", "applied", "screen", "interview", "offer", "rejected", "not-pursuing"]`
- `Pipeline = Literal["idle", "analyzing", "analyzed", "drafting", "ready", "error"]`

## Evidence file
- `Contact`: name, location, phone, email, linkedin — all `str = ""`.
- `Bullet`: id: str; text: str; metrics: list[str]; tags: list[str]; story: str = "";
  status: Status = "needs-check"; source: str = ""; flags: list[str].
- `Role`: id: str; employer: str; title: str; location: str = ""; start: str = "" (format
  "YYYY-MM" or "YYYY"); end: str = "" (empty means present); summary: str = "";
  bullets: list[Bullet]; status: Status = "needs-check"; collapse: bool = False.
- `Credential`: id; name; institution: str = ""; year: str = "";
  state: Literal["completed", "in-progress", "coursework"] = "completed";
  wording: str = "" (the exact line to print); status: Status = "needs-check".
- `Award`: id; title; issuer: str = ""; year: str = ""; status: Status = "needs-check".
- `Skill`: id; name; status: Status = "needs-check".
- `Lane`: name: str; keywords: list[str].
- `Preferences`: lanes: list[Lane]; dealbreakers: list[str]; region: Literal["CA","US"] = "CA";
  max_pages: int = 2; salary_floor: str = ""; earliest_year: int | None = None
  (roles that END before this year are left off documents).
- `Voice`: samples: list[str]; banned_words: list[str]; opening_line: str = "".
- `ScreenerAnswer`: question: str; answer: str.
- `EvidenceFile`: schema_version: str = "groundwork/1"; contact: Contact (default_factory);
  headline: str = ""; summary: str = ""; roles: list[Role]; credentials: list[Credential];
  awards: list[Award]; skills: list[Skill]; never_claim: list[str];
  preferences: Preferences (default_factory); voice: Voice (default_factory);
  screener_bank: list[ScreenerAnswer].

### EvidenceFile methods
- `find(item_id: str) -> Role | Bullet | Credential | Award | Skill | None` — searches roles,
  their bullets, credentials, awards, skills.
- `set_status(item_id: str, status: Status) -> bool` — sets status on the found item, returns
  False if not found. Confirming a bullet also confirms its parent role if the role is
  "needs-check".
- `confirmed_roles() -> list[Role]` — roles with status confirmed, sorted most recent first
  (sort key: `end or "9999"` descending, then `start` descending).
- `confirmed_bullets() -> list[tuple[Role, Bullet]]` — confirmed bullets inside confirmed roles,
  in the same role order.
- `corpus() -> str` — lowercase text of everything confirmed: headline, summary, role titles,
  employers, bullet texts and tags, credential names and wording, award titles, skill names.
- `stats() -> dict[str, int]` — counts of items (roles + bullets + credentials + awards +
  skills) by status, keys "confirmed", "needs-check", "retired", "total".
- `to_json_resume() -> dict` — export in JSON Resume shape: basics (name, email, phone,
  url = linkedin, label = headline, summary, location.city = location), work (name=employer,
  position=title, startDate, endDate, highlights = confirmed bullet texts), education
  (institution, area=name, endDate=year), awards (title, awarder, date), skills (name).
  Confirmed items only.

## Dates (module-level helpers)
- `MONTHS = ["Jan","Feb",...,"Dec"]`
- `parse_ym(s: str) -> tuple[int, int | None] | None` — "2013-02" -> (2013, 2); "2013" -> (2013, None);
  "" or junk -> None.
- `format_ym(s: str) -> str` — "2013-02" -> "Feb 2013"; "2013" -> "2013"; "" -> "Present".
- `format_range(start: str, end: str) -> str` — f"{format_ym(start)} – {format_ym(end)}" using an
  en dash (U+2013) with single spaces.
- `months_between(start: str, end: str, today: date | None = None) -> int` — inclusive month count;
  empty end means today; a year-only start counts from January, a year-only end counts to December.
- `slugify(text: str, max_len: int = 40) -> str` — lowercase ascii, non-alphanumerics to "-",
  collapsed and trimmed.

## Job posting and analysis
- `Requirement`: id: str; text: str (posting's own words); kind: Literal["basic","preferred"];
  category: Literal["experience","skill","tool","education","credential","language","location",
  "authorization","other"] = "other"; years: int | None = None.
- `Posting`: title: str = ""; company: str = ""; location: str = ""; remote: str = "";
  pay_range: str = ""; level: str = ""; ai_screening_disclosed: bool = False;
  requirements: list[Requirement]; key_terms: list[str]; summary: str = "".
- `RequirementMatch`: requirement_id: str; evidence_ids: list[str]; note: str = "";
  met: bool = False.
- `Verdict`: grade: Grade; label: str; basic_met: int; basic_total: int; preferred_met: int;
  preferred_total: int; knockouts: list[str]; gaps: list[str]; in_lane: bool = False;
  lane: str | None = None; reasons: list[str]; years_total: float = 0.0.

## Tailored documents
- `BulletChoice`: bullet_id: str; text: str.
- `RolePlan`: role_id: str; bullets: list[BulletChoice].
- `TailorPlan`: headline: str = ""; summary: str = ""; skills: list[str]; hiring_problem: str = "";
  lead_bullet_id: str = ""; roles: list[RolePlan].
- `ResumeRole`: title; employer; location: str = ""; dates: str; bullets: list[str].
- `ResumeDoc`: name; contact_line: str; headline: str = ""; summary: str = ""; skills: list[str];
  roles: list[ResumeRole]; earlier: str = "" (one line for collapsed roles);
  education: list[str]; awards: list[str].
- `CheckResult`: name: str; ok: bool; detail: str = "".

## Applications and settings
- `StatusChange`: status: TrackStatus; at: str (ISO timestamp).
- `Application`: id: str; created: str; updated: str; posting_text: str;
  posting: Posting | None = None; matches: list[RequirementMatch]; verdict: Verdict | None = None;
  plan: TailorPlan | None = None; resume: ResumeDoc | None = None; letter: str = "";
  why_note: str = ""; checks: list[CheckResult]; issues: list[str]; files: dict[str, str];
  pipeline: Pipeline = "idle"; stage: str = ""; error: str = "";
  status: TrackStatus = "drafted"; history: list[StatusChange]; notes: str = "";
  source: Literal["cold","referral","recruiter","alert"] = "cold"; applied_on: str = "".
- `Settings`: ollama_url: str = "http://127.0.0.1:11434"; writer_model: str = "gpt-oss:20b";
  parser_model: str = "gpt-oss:20b".
