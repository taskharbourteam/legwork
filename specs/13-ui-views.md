# Spec: the Groundwork UI — files, helpers and views

## Files
- ui/index.html — shell: <aside class="sidebar"> (brand, nav, status line) and <main id="view"><div class="page"></div></main>,
  <div class="toast-wrap" aria-live="polite">, <link rel="stylesheet" href="/ui/styles.css">,
  <script type="module" src="/ui/js/main.js">. Nav links (href hash routes) with inline SVG icons:
  Home (#/home), Evidence (#/evidence), New application (#/new), Tracker (#/tracker), Settings (#/settings).
  Each `a.nav-item` has `data-route="home|evidence|new|tracker|settings"`.
- ui/js/api.js — `export const api = { get(path), put(path, body), post(path, body), patch(path, body),
  del(path), upload(path, formData) }` using fetch on "/api" + path, JSON in/out; non-2xx throws
  Error(detail from JSON or status text).
- ui/js/dom.js — exports:
  `h(tag, attrs = {}, ...children)` creates elements; attrs: class, text (textContent), html is NOT
  allowed, on<Event> handlers (e.g. onclick), dataset via data-*, boolean props (disabled, checked,
  hidden), value, everything else setAttribute; children may be strings (text nodes), nodes, arrays, null/false (skipped).
  `icon(name, size = 20)` returns an inline SVG element (stroke currentColor, 1.75 width, round caps) for
  names: home, file, plus, list, settings, check, x, dash, lock, sun, upload, download, edit, trash,
  arrow-left, chevron-right, sparkle, alert.
  `toast(message, kind = "ok")`, `busy(button, promiseFn)` (adds .busy + disabled while the promise runs,
  restores after, returns the promise result), `gradePill(grade, label, large = false)`,
  `statusPill(status)` (labels: drafted "Drafted", applied "Applied", screen "Screening", interview
  "Interview", offer "Offer", rejected "Rejected", not-pursuing "Not pursuing"), `fmtDate(iso)` ("Dec 3"
  or "Dec 3, 2025" when not this year), `greeting()` ("Good morning" <12h, "Good afternoon" <17h,
  else "Good evening"), `emptyState(title, text, actionLabel, href)`, `stepper(current)` (steps
  "Paste the posting", "Read your fit", "Review your drafts"; steps before current are done),
  `TRACK_STATUSES` array in funnel order.
- ui/js/main.js — hash router. Routes: "#/home" (default), "#/evidence", "#/new", "#/app/<id>",
  "#/tracker", "#/settings". Each view module exports `async function render(page, params)` that fills
  `page` (the .page div, cleared before each render) and may return a cleanup function (for timers).
  Sets `.active` on the matching nav item ("app" routes highlight "tracker"), sets document.title
  "<View> · Groundwork", scrolls to top, and refreshes the sidebar Ollama status from GET /api/health
  every 30 s ("Local AI ready" with .dot.ok, or "Ollama isn't running" with .dot.bad).
- ui/js/views/home.js, evidence.js, apply.js (exports renderNew and renderApp), tracker.js, settings.js.

## Views
### Home
H1 `${greeting()}, ${first name}` (first word of evidence contact name; just greeting() when empty).
Subtitle "Every application starts from proof you've already earned."
A `.card.sun` hero: h2 "Ready for the next one?", text "Paste a posting and get an honest fit check,
then a resume and letter built only from your confirmed evidence." and `.btn-primary.btn-lg`
"Start a new application" -> #/new.
`.grid-4` stat tiles: "Applications" (stats.total), "Applied" (applied_or_later), "Callbacks"
(callbacks), "Evidence confirmed" (`${confirmed} of ${total}`).
Evidence card: title "Your evidence file", progress bar confirmed/total, text "N items still need your
check" (or "Everything is confirmed. Nice." when 0), `.btn-secondary` "Review evidence" -> #/evidence.
When the evidence has no roles show instead a `.callout` "Start by importing your resume or career notes."
with a button to #/evidence.
Recent applications card: up to 5 rows (title, company, grade pill, status pill, fmtDate(updated))
-> #/app/<id>; emptyState when none.

### Evidence (#/evidence)
H1 "Your evidence", subtitle "Groundwork only writes what you confirm here. Confirm a line when you
could back it up in an interview." Actions row on the right of the header: "Import a file" (.btn-secondary,
opens the import card), "Export" (.btn-ghost, links to /api/evidence/export?format=groundwork with download).
Progress card: `${confirmed} of ${total} confirmed`, .progress, and pills "N confirmed", "N need a check", "N retired".
Import card (shown when there are no roles, or after clicking Import): drop zone (dashed 2px --line-strong,
radius --r-lg, 32px padding, upload icon, "Drop your resume, LinkedIn PDF or career notes here",
"or choose a file" button that opens a hidden <input type=file accept=".md,.txt,.docx,.pdf,.json">),
an "Or paste text" textarea, a mode select ("Add to my evidence" merge / "Start over" replace) when roles
exist, and .btn-primary "Build my evidence file". While importing: loader-card showing the job's progress
text (poll GET /api/jobs/<id> every 1.5 s); on done toast "Imported. Now check each line." and re-render.
`.section-tabs`: Profile, Experience, Education & awards, Skills, Never claim, Preferences (anchors).
- Profile card: fields name, location, phone, email, LinkedIn, headline, summary (textarea). Save button ->
  PUT /api/evidence with the whole edited evidence object.
- Experience: one card per role (most recent first by end/start). Header: h3 title, line
  "employer · location · dates", status pill, `.btn-sm.btn-secondary` "Confirm all" (POST /api/evidence/status
  with the role id + all its non-retired bullet ids, status confirmed). Checkbox "Show as one line on
  resumes (older role)" bound to role.collapse (saves via PUT). Each bullet `.bullet-row`: status pill,
  text (+ tags as .tag chips + flags in .flags), actions: "I can back this up" (.btn-sm.btn-secondary with
  check icon; hidden when confirmed), "Edit" (.btn-sm.btn-ghost: swaps text for a textarea + Save/Cancel;
  saving edits the bullet text, sets status needs-check... no: keeps status confirmed only if unchanged,
  otherwise needs-check, then PUT), "Retire" (.btn-sm.btn-danger; when retired show "Restore").
  "Add a line" button at the bottom of each role adds a new needs-check bullet (id "b-" + role id + "-n" + timestamp).
- Education & awards: same row pattern for credentials (show wording or name) and awards.
- Skills: .chips; each chip shows the name and a status icon; clicking toggles confirmed/needs-check;
  input + "Add" to add a confirmed skill.
- Never claim: .chips with remove buttons, input + "Add". Explainer: "Groundwork will never put these on a
  document, even when a posting asks for them."
- Preferences: target lanes (each: name input + keywords input comma separated + remove), "Add a lane";
  dealbreakers chips; region select (Canada / United States); max pages select (1 page / 2 pages);
  "Leave off roles that ended before" number input; writing samples: up to 4 textareas ("Paste something
  you wrote yourself: an email, a post, your best cover letter."). One Save button for the card.
All saves: PUT /api/evidence with the full evidence object, toast "Saved", then re-render with the response.

### New application (#/new) — apply.js renderNew
stepper(1). H1 "New application", subtitle "Paste the whole posting. You'll get an honest fit check first,
then drafts." Card: label "Job posting" with a textarea (min-height 320px, placeholder "Paste the full job
posting here, including the requirements..."), select "How did you find it?" (Job board=cold, Referral,
Recruiter, Job alert=alert), char count hint, `.btn-primary.btn-lg` "Check my fit" (disabled until 200+
characters). Below the button a .hint "Runs on your Mac with your local AI. Usually under a minute."
Submit -> POST /api/applications -> location.hash = "#/app/<id>". If the evidence has no confirmed items,
show a `.callout.warn` above the card: "You haven't confirmed any evidence yet, so every requirement will
look unmet." with a link to #/evidence.

### Application (#/app/<id>) — apply.js renderApp
Polls GET /api/applications/<id> every 1500 ms while pipeline is "analyzing" or "drafting" (re-render only
the changing parts or the whole page; the cleanup function clears the timer).
Header: `.btn-ghost` back link "All applications" (#/tracker); H1 posting.title (or "Reading the posting…");
subtitle with company · location · remote · pay range (non-empty parts); on the right a `.btn-danger.btn-sm`
"Delete" (confirm() first, DELETE, then go to #/tracker). stepper: 1 when analyzing, 2 when analyzed/drafting,
3 when ready.
- analyzing: loader-card with stage text and hint "This runs on your Mac with your local AI."
- error: `.callout.bad` with the error text and a "Try again" button (analyze errors: POST a new application
  with the same posting text and navigate to it; draft errors: POST draft again).
- Verdict card (analyzed, drafting, ready): gradePill(large) + h2 label + one sentence by grade:
  strong "You meet every must-have. Go for it."; stretch "A normal stretch: worth applying. Your documents
  won't mention the gaps."; long-shot "A long shot. Apply if you like, ideally with a referral first.";
  knockout "Heads up: this posting asks for something on your never-claim or dealbreaker list."
  Reasons as a short list. Knockouts in a `.callout.bad`. Lane pill ("In your lane: X" / "Outside your
  target lanes"). AI screening `.callout.info` when disclosed: "This posting says AI helps screen
  applicants. Your resume states each must-have in plain words."
- Requirements card: h2 "How your evidence lines up", `.card-sub` with lock icon "Only you see this. Gaps
  never appear in your documents." Must-haves first, then nice-to-haves; each `.req` row: met/unmet icon,
  requirement text, `.tag` "Must-have"/"Nice-to-have", note; clicking toggles `.open` and shows the matched
  evidence lines (look the ids up in the evidence from GET /api/evidence).
- analyzed: card "Write your drafts": label "In your own words, why this job? (optional)" textarea (3 rows,
  placeholder "Two or three rough sentences. Groundwork keeps your reasons and your wording.") and
  `.btn-primary.btn-lg` "Write my resume and cover letter" -> POST draft, then poll.
- drafting: loader-card with the stage.
- ready: `.callout` (sun) "What this manager likely needs: <plan.hiring_problem>".
  `.grid-2`: left card "Resume" with the `.paper` preview built from app.resume (name, contact line,
  headline, SUMMARY, SKILLS joined with " • ", EXPERIENCE roles: role-line with "Title, Employer" and
  dates, location muted, bullets; earlier line; EDUCATION; AWARDS) and an "Edit bullets" toggle that turns
  every bullet into a textarea + "Save changes" (PUT documents {resume}); right card "Cover letter": textarea
  (auto-grows, 18 rows min) with the letter, `.word-count` pill ("212 words", .over when > 250), "Save letter"
  (PUT documents {letter}).
  Card "Pre-send checks": every check as `.check-row` (icon, name, detail muted); then, if app.issues,
  a `.callout.warn` "Notes from the fact checker" with a list.
  Card "Files": download buttons (anchors with download attribute, `.btn-secondary` with download icon)
  "Resume (PDF)", "Resume (Word)", "Cover letter (PDF)", "Cover letter (Word)" -> /api/applications/<id>/files/<kind>.
  Then a row: status select (all TRACK_STATUSES) bound to PATCH, and `.btn-primary` "I've applied" (PATCH
  status applied; hidden when status is already applied or later). Copy: "Groundwork never submits for you.
  Review, then press Submit on the employer's site yourself."

### Tracker (#/tracker)
H1 "Tracker", subtitle "Every application and where it stands." `.funnel` with tiles Drafted, Applied,
Screening, Interview, Offer (counts from GET /api/stats by_status) and chevrons. Under it a .hint: when
applied_or_later < 40, "Callback rates settle after about 40 applications. Keep going." else
"X callbacks from Y applications (Z%)". Filter chips (All + each status). `table.table`: Role (title bold +
company muted), Fit (gradePill), Lane (tag or "—"), Status (a <select> that PATCHes on change; clicking it must
not open the row), Applied (fmtDate or "—"), Updated (fmtDate). Rows are clickable -> #/app/<id>.
emptyState when none: "No applications yet", "Your first one is a paste away.", "Start a new application", "#/new".

### Settings (#/settings)
H1 "Settings". Card "Local AI": status (dot + "Ollama is running" / "Ollama isn't running. Open the Ollama
app, then refresh."), Ollama address input, selects "Model for reading postings" and "Model for writing"
filled with the installed model names, Save (PUT /api/settings). Card "Your data": folder path (monospace),
buttons "Export evidence (Groundwork)" and "Export as JSON Resume" (download links), and a privacy list:
"Everything stays on this Mac.", "Groundwork talks only to Ollama on this computer.", "Nothing is ever sent or
submitted for you."
