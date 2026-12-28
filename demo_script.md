# 3-minute demo script + review prep

Record your screen, run the commands, say the lines. Nothing here needs
an API key; show LangSmith traces only if you set them up (step 5).

## Demo (3 minutes)

- **0:00** "This is a voice agent that confirms tomorrow's repair visits.
  Ten visits, three technicians, four customers waiting. Text simulation,
  mock data."
- **0:20** Run `python3 voice_agent.py --demo`. Point at the call
  responses: confirmed, cancelled, no-answer, wrong key — "every response
  is saved, including no-answer and wrong key."
- **0:50** Point at a Hindi detail line (Priya Nair): "Hindi free text
  becomes structured JSON — appliance, problem, landmark, slot."
- **1:15** Point at Nikhil Das: "Burning smell — urgent, so it goes to a
  human, not into the schedule."
- **1:35** Point at the schedule: "Cancelled and rescheduled slots are
  filled from the waiting list, in order. No technician slot is booked
  twice — the code claims each slot once, and PostgreSQL has a unique
  constraint for the same rule."
- **2:00** Run `python3 voice_agent.py`. Walk the 8 test cases quickly,
  one line each (README has the one-liners). Spend longest on case 5
  (full slot refused) and case 7 (unknown cost — "the agent says it
  does not know and hands off; it never invents a price").
- **2:40** Show `integration_design.md` diagram and `schema.sql` /
  `mongo_examples.json`: "PostgreSQL for bookings where correctness
  matters, MongoDB for transcripts and decision logs."
- **2:55** Close: "LangGraph connects the three agents with conditional
  routing to a human handoff; LangChain does structured output;
  LangSmith traces each run."

## Still yours to do before submitting (deadline 28 Dec evening)

1. Push this folder to your own GitHub repo (public or invite-only, as
   Shramii prefers) — the submission needs *your* repository link.
2. Record the 3-minute demo video using the script above.
3. Optional but scored: `pip install -r requirements.txt`, set
   `LANGSMITH_API_KEY`, run `python3 graph.py`, save one successful and
   one handoff trace link.
4. Reply to hr@shramii.com in the same thread with your full name, repo
   link, demo video and the two traces. Do not send before you can
   explain the code — read the Q&A below first.

## 20-minute review: likely questions

- **Why three agents, not one prompt?** Each step has different rules and
  failure modes; separating them makes routing explicit (confirm →
  details, urgent → human) and each part testable on its own.
- **Where is LangGraph?** `graph.py`: shared state, three nodes,
  conditional edges to decision or human. `voice_agent.py` runs the same
  nodes offline so the demo never depends on a key.
- **How does Hindi work?** The detail agent returns the same JSON schema
  for Hindi or English; production uses LangChain structured output, and
  `training_samples.jsonl` shows 10 examples of the mapping.
- **How do you stop double-booking?** Twice: the decision agent claims
  each (technician, slot) once, and PostgreSQL enforces
  `UNIQUE (technician_id, visit_date, slot)`.
- **Why PostgreSQL and MongoDB?** Bookings are relational and must be
  exactly correct; transcripts/logs are semi-structured documents whose
  shape evolves.
- **What if the agent doesn't know?** RAG answers only from `faq.json`;
  unknown → say so, save transcript, human handoff. No invented prices.
- **What about safety / consent?** Urgent words stop the flow and a human
  calls; "do not call me again" sets `do_not_call` and suppresses calls.
- **Real phone calls?** Swap the text simulation for Twilio/Exotel IVR:
  DTMF webhooks feed the same calling agent; call only your own number or
  numbers that agreed, per the assignment.
