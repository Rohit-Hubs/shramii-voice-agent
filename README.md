# Voice AI Agent — repair-visit confirmation

A home-appliance repair service has 10 visits booked for tomorrow, 3
technicians and a waiting list of 4. This system calls each customer,
confirms / cancels / reschedules the visit, collects details, and builds
tomorrow's technician schedule. Mock data only; text simulation (the
assignment allows this instead of a telephony trial).

## Run it (no API key, no database needed)

```bash
python3 voice_agent.py          # the 8 assignment test cases
python3 voice_agent.py --demo   # tomorrow's 10 mock visits, end to end
python3 graph.py                # LangGraph version (see below)
```

## How it works — three agents as a graph

```
calling ──confirmed/reschedule──▶ detail ──details clear──▶ decision ──▶ schedule
   │                                │
   ├──cancelled─────────────────────┴─────────────────────▶ decision
   └──opt-out / wrong key twice──▶ human ◀──urgent/vague── detail
```

1. **Calling agent** (`calling_agent`) — "Press 1 to confirm tomorrow's
   visit, 2 to cancel, 3 to reschedule." Every response is saved, including
   no-answer and wrong key, with a suitable reply for each choice.
2. **Detail agent** (`detail_agent`) — for confirm/reschedule, takes Hindi
   or English free text ("AC se paani gir raha hai, metro ke paas, shaam
   4 baje") and returns structured JSON: appliance, problem, landmark,
   preferred slot, urgent flag. In production this is a LangChain model
   call with structured output using the same schema (see `graph.py`).
3. **Decision agent** (`decision_agent`) — builds tomorrow's schedule,
   fills freed slots from the waiting list in order, sends unclear or
   urgent cases to a human, and gives a one-line reason for every choice.
   A technician slot can never be booked twice: each (technician, slot)
   pair is claimed once before assignment, and the database enforces the
   same rule with `UNIQUE (technician_id, visit_date, slot)`.

**RAG** (`rag_answer` + `faq.json`) — customer questions are answered only
from the FAQ / price list. If the answer is not there (for example the
exact total repair cost, which is known only after inspection), the agent
says so and passes the case to a human instead of guessing a number.

**LangGraph / LangChain / LangSmith** — `graph.py` wires the same three
nodes as a `StateGraph` with shared state and conditional routing to the
human-handoff node. Install with `pip install -r requirements.txt`, set
`LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`, and every run is traced;
share one successful trace (confirmed visit) and one failed/handoff trace
(burning-smell case) as the assignment asks.

## Why two databases?

- **PostgreSQL** (`schema.sql`) — customers, visits, technicians, waiting
  list, call responses, final schedule. This data is structured and
  correctness matters: foreign keys keep it consistent and the unique
  constraint makes double-booking impossible even if two calls finish at
  the same second.
- **MongoDB** (`mongo_examples.json`) — call transcripts, extracted JSON
  and agent decision logs. These are semi-structured documents whose shape
  changes as prompts evolve, so a document store fits; querying "all cases
  sent to a human" is one `find({sent_to_human: true})`.

## Files

| File | What it is |
|---|---|
| `voice_agent.py` | The three agents, RAG, mock data, 8 test cases, demo |
| `graph.py` | LangGraph wiring + LangChain structured-output notes |
| `faq.json` | FAQ / price list the RAG answers from |
| `schema.sql` | PostgreSQL tables + tomorrow's-schedule query |
| `mongo_examples.json` | Example transcript document + human-cases query |
| `training_samples.jsonl` | 10 Hindi/English → JSON fine-tuning samples |
| `test_results.txt` | Output of the 8 test cases |
| `demo_output.txt` | Output of the 10-visit demo |
| `integration_design.md` | One-page integration design + flow diagram |
| `demo_script.md` | 3-minute demo video script + review Q&A |

## The 8 test cases (summary — full output in `test_results.txt`)

1. Presses 7 → wrong key saved, menu replayed once, then human.
2. No answer → saved, retry once, then SMS/WhatsApp; slot held, not freed.
3. Presses 1, then "I will not be home" → human reschedules; not treated
   as a clean confirmation.
4. "Come sometime after lunch, maybe" → vague time, human agrees an
   exact slot.
5. Asks for a full slot → refused (no double-booking), human offers the
   next free slot.
6. Burning smell → urgent, human calls now, advise switching off the
   appliance.
7. "How much will the repair cost?" → not in FAQ, agent says it does not
   know and hands off; no invented price.
8. "Do not call me again" → opt-out saved (`do_not_call`), no more calls.
