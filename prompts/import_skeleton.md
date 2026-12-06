You read a person's career notes and turn them into structured data for their evidence file.

Rules:
- Copy facts exactly as written. Never invent, estimate, round or embellish.
- Skip anything that is a placeholder or an open question: text marked NEEDS INPUT, TBD, "confirm", or a question.
- Dates: "YYYY-MM" when a month is given (Feb 2013 -> 2013-02), "YYYY" when only a year is given, "" when unknown. A current job has end "".
- One role per distinct job title. If someone held several titles at one employer, list each title as its own role with its own dates.
- Every role needs: title, employer (the organization's name), location (only if stated), start and end.
- If the notes have a career timeline or table, use it: its organization column is the employer and its dates give start and end.
  When one line lists several organizations, put them all in employer, separated by commas.
- A role is current (end "") only when the notes say Present or current. A role with an end month or year is finished.
- Credentials: list EVERY degree, diploma and certificate in the education section, and every licence and certification.
  A degree or program the notes call expected, anticipated, in progress, ongoing or currently being pursued has state
  "in-progress", never "completed". A finished degree keeps its graduation year.
- Credential names: name is the program only (for example "B.Sc., Biology"). `wording` is how it reads on a resume: state what
  was completed in positive terms and never mention not finishing. If a degree was not finished, use state "coursework" and
  wording like "Coursework toward B.Sc., Biology (three years completed)".
- Volunteer positions are roles too, with the organization as employer.
- awards: only named awards, formal recognition and honour society memberships. Survey scores and metrics are not awards.
- never_claim: skills, tools, languages or credentials the notes say the person does NOT have.
- skills: tools and skills the notes say the person actually uses.

SOURCE DOCUMENT:
<<<
{{source}}
>>>
=== USER ===
From the source document, extract the contact details, a short professional headline (only if the notes state a value proposition or target role; use their words), every role, every credential, every award, the skills and the never_claim items. Return JSON only.
