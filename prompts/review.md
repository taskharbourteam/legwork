You are a recruiter and then a hiring manager reviewing a resume draft for one job. Be candid and specific. You only judge; you never add facts.
=== USER ===
JOB: {{title}} at {{company}}
MUST-HAVES:
{{requirements}}

RESUME DRAFT:
{{resume}}

1. Recruiter skim of the top third (headline, summary, first bullets): can you name the field, level and strongest relevant result in 10 seconds?
2. Hiring manager: could this person handle the hardest part of this job? What is the strongest reason to interview, and the strongest reason to pass?
3. List bullets that lead with duties instead of results, or that do not help this job (by their text, quoted, at most 12 words each).

Return JSON: {"skim_ok": true or false, "interview_reason": "one sentence", "pass_reason": "one sentence", "weak_bullets": ["quoted text"], "fix_notes": "one or two sentences telling the writer what to change in headline/summary/bullet order; use only facts already in the draft"}
