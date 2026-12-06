# Spec: the Groundwork UI — design system ("Morning light")

A local single-page app in plain HTML, CSS and ES-module JavaScript. No frameworks, no CDNs, no
build step, works offline. Served by FastAPI at "/" with static files under "/ui/".

## Design intent
Applying for jobs is stressful. The interface should feel calm, light and hopeful: warm paper
background, a soft sunrise glow at the top of each page, generous white space, one clear primary
action per screen, plain encouraging language. Use the graphic designer's toolkit deliberately:
- Visual hierarchy: one H1 per view, a short subtitle, then cards. Size and weight, not colour, carry rank.
- Proximity and grouping: related controls live in the same card; 24px inside cards, 24–32px between cards.
- Alignment: everything on an 8px grid, left-aligned text, one content column max 1040px wide.
- Contrast: body text meets WCAG AA (4.5:1). Status always uses colour + icon or text, never colour alone.
- Consistency: the same pill, button and card styles everywhere. Repetition builds trust.
- Progressive disclosure: details (evidence ids, notes, tags) open on demand.
- Feedback: every action answers within 100ms (button busy state, toast, live progress text).
- Recognition over recall: show the user's own words and data; label every control in sentence case.

## Tokens (CSS custom properties on :root)
Colours:
--bg #FBF8F4; --glow #FFF1E2 (sunrise haze); --surface #FFFFFF; --surface-2 #F6F2EC;
--line #ECE6DD; --line-strong #DCD3C6;
--ink #1E2A3A; --ink-2 #475467; --ink-3 #687385;
--primary #2F6BD8; --primary-hover #2459BC; --primary-soft #EAF1FD; --primary-ink #1D4F9F;
--sun #F4A259; --sun-soft #FFF1E3;
--green #2E8A57; --green-soft #E6F4EC; --amber #A86B12; --amber-soft #FDF3E1;
--coral #C2503A; --coral-soft #FCEBE7;
Type: --font-body "Inter", -apple-system, "Segoe UI", system-ui, sans-serif;
--font-display "Fraunces", Georgia, "Times New Roman", serif.
Sizes: --fs-xs 12.5px; --fs-sm 13.5px; --fs-base 15px; --fs-md 17px; --fs-lg 22px; --fs-xl 32px; --fs-num 30px.
Spacing: --s1 4px; --s2 8px; --s3 12px; --s4 16px; --s5 24px; --s6 32px; --s7 48px; --s8 64px.
Radius: --r-sm 8px; --r 12px; --r-lg 16px. Shadows: --shadow-1 0 1px 2px rgba(30,42,58,.05), 0 1px 1px rgba(30,42,58,.03);
--shadow-2 0 6px 24px rgba(30,42,58,.08). Focus: --focus 0 0 0 3px rgba(47,107,216,.30).

Fonts: @font-face "Inter" from /ui/fonts/InterVariable.ttf (font-weight 100 900) and "Fraunces" from
/ui/fonts/Fraunces-Variable.ttf (font-weight 100 900), font-display swap.
Body: 15px/1.55 Inter, colour --ink, background --bg, -webkit-font-smoothing antialiased.
h1: Fraunces 32px/1.2, weight 600, letter-spacing -0.01em, margin 0 0 8px. h2: Fraunces 22px/1.3 weight 600.
h3: Inter 16px/1.4 weight 650. .subtitle: 16px, --ink-2, max-width 60ch, margin-bottom 32px.
.muted: --ink-3. .small: 13.5px.

## Layout
- `body` is a CSS grid: `grid-template-columns: 248px 1fr; min-height: 100vh`.
- `.sidebar`: sticky full-height, background --surface, border-right 1px --line, padding 24px 16px,
  flex column. Top: `.brand` (inline SVG sun-rise mark 28px + "Groundwork" in Fraunces 20px 600).
  Then `nav.nav` with `a.nav-item` (flex, gap 12px, height 40px, padding 0 12px, radius --r-sm,
  --ink-2, 15px 500; icon 20px). Hover: --surface-2. Active `.nav-item.active`: background
  --primary-soft, colour --primary-ink, weight 600, plus a 3px --primary bar on the left (::before).
  Bottom (margin-top auto): `.status-line` with a `.dot` (8px circle; .dot.ok --green, .dot.bad --coral)
  and text, then `.privacy-note` (12.5px --ink-3) "Your data stays on this Mac."
- `main#view`: padding 40px 48px 64px; background: linear-gradient(180deg, var(--glow) 0, var(--bg) 320px).
  Inner `.page` max-width 1040px, margin 0 auto.
- Under 900px wide: grid becomes one column; sidebar becomes a top bar (row layout, nav scrolls
  horizontally, status line hidden); main padding 24px 20px.

## Components (class contract — JS uses exactly these names)
- `.card` surface, 1px --line border, radius --r-lg, padding 24px, --shadow-1. `.card + .card` margin-top 24px.
  `.card-title` (h2 inside card; Fraunces 20px) and `.card-sub` (--ink-2, 14px, margin-bottom 16px).
  `.card.soft` background --surface-2, no shadow. `.card.sun` background --sun-soft, border-color #F6D9B8.
- `.row` flex, gap 12px, align-items center, flex-wrap wrap. `.spread` justify-content space-between.
  `.stack` flex column gap 12px. `.grid-2` two equal columns gap 24px (one column under 1000px).
  `.grid-4` four columns gap 16px (two under 900px).
- Buttons: `.btn` inline-flex, gap 8px, height 40px, padding 0 18px, radius 10px, border 1px transparent,
  15px weight 600, cursor pointer, transition 120ms. `.btn-primary` --primary bg, white text, hover --primary-hover.
  `.btn-secondary` white bg, --line-strong border, --ink text, hover --surface-2. `.btn-ghost` transparent,
  --primary-ink text, hover --primary-soft. `.btn-danger` transparent, --coral text, hover --coral-soft.
  `.btn-lg` height 48px, padding 0 24px, 16px. `.btn-sm` height 32px, padding 0 12px, 13.5px.
  `.btn[disabled]` opacity .5, cursor not-allowed. `.btn.busy` shows a 14px spinning ring (::after) and
  keeps its width. All focus-visible: box-shadow --focus, outline none.
- Pills: `.pill` inline-flex, gap 6px, height 24px, padding 0 10px, radius 999px, 12.5px weight 600, white-space nowrap.
  Grades: `.pill.strong` (--green-soft/--green), `.pill.stretch` (--primary-soft/--primary-ink),
  `.pill.long-shot` (--amber-soft/--amber), `.pill.knockout` (--coral-soft/--coral).
  Evidence status: `.pill.confirmed` (green), `.pill.needs-check` (amber), `.pill.retired` (--surface-2/--ink-3).
  Track status: `.pill.st-drafted` neutral, `.pill.st-applied` blue, `.pill.st-screen` and `.pill.st-interview`
  green, `.pill.st-offer` (sun: --sun-soft bg, #9A5A12 text), `.pill.st-rejected` (--surface-2/--ink-3),
  `.pill.st-not-pursuing` (--surface-2/--ink-3). `.pill.lg` height 32px, 14px, padding 0 14px.
  `.tag` smaller neutral chip: height 22px, 12px, --surface-2, --ink-2, radius 6px, padding 0 8px.
- Forms: `label.field` (stack, gap 6px; label text 13.5px weight 600 --ink-2). `input, select, textarea`:
  1px --line-strong border, radius 10px, padding 10px 12px, 15px, background white, width 100%;
  focus: border --primary + --focus. textarea line-height 1.5, resize vertical. `.hint` 13px --ink-3.
- `.progress` 8px track --surface-2 radius 999px; `.progress > span` fill with
  linear-gradient(90deg, var(--primary), #5E9BF2) and a width transition.
- `.stat` tile: card with `.stat-label` (13.5px --ink-2) and `.stat-num` (Fraunces 30px 600, --ink).
- `.stepper`: row of `.step` items joined by a 1px line; each `.step` has `.step-dot` (24px circle with
  number) and label. `.step.done .step-dot` --green bg white check; `.step.current .step-dot` --primary bg
  white; upcoming --surface-2 bg --ink-3. Labels 13.5px; current label --ink weight 600.
- `.loader-card` (card) with `.shimmer` bar (6px tall, animated gradient sweep --primary-soft → --primary
  → --primary-soft, 1.4s infinite) and `.stage` text (17px weight 600) and a `.hint`.
- `.req` rows for requirements: grid `28px 1fr auto`, gap 12px, padding 12px 0, border-bottom 1px --line.
  `.req-icon.met` green check circle, `.req-icon.unmet` amber dash circle (inline SVG). `.req-text` 15px,
  `.req-note` 13.5px --ink-3, `.req-evidence` hidden until the row is `.open` (then shows a list of evidence
  lines in --surface-2 boxes, 13.5px).
- `.bullet-row` in the evidence editor: grid `auto 1fr auto`, gap 12px, padding 12px 0, border-bottom 1px
  --line; `.bullet-text`; `.flags` (13px --amber); `.bullet-actions` row of `.btn-sm`.
- `.chips` flex wrap gap 8px; `.chip` 32px pill with optional `button.x` (aria-label "Remove").
- `.paper` resume preview: white, 1px --line, radius 8px, --shadow-2, padding 40px 44px, font 13.5px/1.5
  Inter, colour #111. `.paper h4` (section heading: 12px, letter-spacing .08em, uppercase, weight 700,
  border-bottom 1px #CCC, padding-bottom 4px, margin 18px 0 8px). `.paper .name` 24px 700.
  `.paper .role-line` flex spread; `.paper ul` padding-left 18px.
- `.callout` flex gap 12px, padding 16px, radius --r, background --sun-soft, border 1px #F6D9B8 (sun icon).
  `.callout.info` --primary-soft/--primary-ink, `.callout.warn` --amber-soft, `.callout.bad` --coral-soft.
- `.check-row` flex gap 10px, padding 8px 0 for pre-send checks (green check icon / coral x icon + text + detail).
- `table.table`: width 100%, border-collapse collapse; th 13px --ink-3 weight 600 left, padding 10px 12px,
  border-bottom 1px --line; td padding 14px 12px, border-bottom 1px --line; `tr.clickable:hover` --surface-2, cursor pointer.
- `.funnel` row of `.funnel-step` tiles (stat style) separated by chevrons (`.funnel-arrow`, --ink-3).
- `.empty` centered stack, padding 48px 24px, with an inline SVG illustration (sun rising over a line,
  120px), an h2, a .subtitle and a primary button.
- `.toast-wrap` fixed bottom 24px right 24px; `.toast` --ink bg, white text, radius 10px, padding 12px 16px,
  --shadow-2, fade/slide in; `.toast.bad` --coral bg.
- `.word-count` pill; `.word-count.over` amber.
- `.section-tabs` sticky row of anchor links (`a.tab`, `.tab.active` underline 2px --primary) below the H1.
- `@media (prefers-reduced-motion: reduce)` turns off animations and transitions.
