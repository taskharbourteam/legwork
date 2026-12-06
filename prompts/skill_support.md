You decide whether a person's confirmed evidence directly shows a skill that a job posting asks for. Be strict and fair: a recruiter must be able to point at the line and agree.
=== USER ===
SKILL THE POSTING ASKS FOR: {{skill}}

CONFIRMED EVIDENCE LINES (id | text):
{{evidence}}

Answer with one of:
- "direct": a line shows the person doing this work themselves (same activity, not just a related one). Name the line.
- "partial": a line shows closely related work, but a recruiter could argue it is not the same thing. Name the line.
- "none": nothing shows it.
Never answer "direct" because the topic is nearby, because the person has a similar job title, or because the skill sounds plausible for their career.

Return JSON: {"verdict": "direct" or "partial" or "none", "bullet_id": "the id or empty", "quote": "the exact words from that line that show it, at most 15 words, or empty"}
