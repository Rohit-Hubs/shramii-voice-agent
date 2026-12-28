# Integration design (one page)

How this plugs into an existing booking platform. No code — design only.

```mermaid
flowchart LR
    BP[Booking platform] -->|GET tomorrow's visits| AG[Voice agent service]
    AG -->|outbound call / IVR| CU[Customer phone]
    CU -->|key press / speech| AG
    AG -->|POST call outcome webhook| BP
    AG --> PG[(PostgreSQL<br/>visits, schedule)]
    AG --> MG[(MongoDB<br/>transcripts, logs)]
    AG -->|urgent / unclear| HU[Human support queue]
    BP -->|SMS technician name + slot| CU
```

## APIs (booking platform → agent, and back)

- `GET /api/visits?date=tomorrow&status=booked` — agent pulls the day's
  visits (customer, phone, appliance, technician, slot) each evening.
- `POST /api/visits/{id}/confirmation` — agent writes back the outcome:
  confirmed / cancelled / rescheduled + extracted details JSON.
- `POST /api/waiting-list/promote` — when a slot frees, the platform
  promotes the first waiting customer into it (same unique-slot rule).
- `GET /api/faq` — FAQ / price list for RAG, versioned so answers are
  auditable against the version used on the call.

## Webhooks (telephony provider → agent)

- `call.answered`, `call.dtmf` (key pressed), `call.no_answer`,
  `call.completed` (with recording + transcript URL).
- Every webhook is idempotent: keyed by `call_id`, so a retried webhook
  never saves a response twice or frees a slot twice.
- Signature-verified (provider secret) so only the provider can post.

## Database tables

PostgreSQL: `customers` (incl. `do_not_call`), `technicians`, `visits`
(with `UNIQUE (technician_id, visit_date, slot)` — double-booking is
impossible at the database level), `waiting_list`, `call_responses`
(every response, including no-answer and wrong key).
MongoDB: `call_transcripts` — transcript, extracted JSON, decision log,
`sent_to_human` flag, LangSmith trace ID for debugging.

## Failure handling

- **No answer / wrong key** — retry once after 30 minutes, then
  SMS/WhatsApp with a confirm link; slot held until the retry, not freed.
- **Model or RAG failure / unknown answer** — never guess: apologise,
  save the transcript, hand off to a human with the reason attached.
- **Urgent words** (burning smell, smoke, shock) — stop the normal flow,
  advise switching off the appliance, human calls immediately.
- **Opt-out** — set `do_not_call`, suppress the number everywhere, keep
  only the audit record.
- **Provider outage** — calls queue with backoff; if the evening window
  is missed, fall back to SMS confirmation so technicians still get a
  schedule.
- **Double-booking race** — two confirmations for one slot: the unique
  constraint rejects the second write; that customer is offered the next
  free slot by a human.
