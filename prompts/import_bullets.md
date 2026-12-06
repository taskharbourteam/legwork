You read a person's career notes and turn them into structured data for their evidence file.

Rules:
- Copy facts exactly as written. Never invent, estimate, round or embellish.
- Skip anything that is a placeholder or an open question: text marked NEEDS INPUT, TBD, "confirm", or a question.

SOURCE DOCUMENT:
<<<
{{source}}
>>>
=== USER ===
List every accomplishment and responsibility in the source document that belongs to this role:
{{role}}

Rules for each bullet:
- One bullet per distinct accomplishment or responsibility, written as a short resume line in plain past tense that starts with a verb (Led, Built, Cut, Trained, Ran, Fixed, Wrote).
- Say only what the source says. Never add a result, benefit, reason or effect the source does not state (no "improving X" or "to ensure Y" unless the source says it).
- Keep every number exactly as the source writes it (75%, 4,000+, 54% to 65%). Never add a number that is not in the source.
- Use only what the source ties to THIS role: the same title at the same employer. Roles can overlap in time (a
  part-time job held alongside another); never borrow lines from a different role or employer.
- Include details from other sections (such as a projects or metrics section) only when the source clearly ties them to this role.
- If the source has no accomplishments or responsibilities for this role, return {"bullets": []}.
- Do not repeat the same accomplishment twice.
- section: the heading of the source section the line was taken from, copied exactly.
- tags: 2 to 5 lowercase skill or theme words (coaching, root-cause analysis, vendor management, workforce management).
- story: 1 to 3 sentences of situation, action and result taken only from the source, or "" if the source gives no detail.
Return JSON only.
