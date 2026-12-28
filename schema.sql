-- PostgreSQL: structured, relational data where correctness matters
-- (who is booked, with whom, at what time - and never twice).

CREATE TABLE customers (
    customer_id   SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    phone         TEXT NOT NULL UNIQUE,
    do_not_call   BOOLEAN NOT NULL DEFAULT FALSE   -- test case 8 sets this
);

CREATE TABLE technicians (
    technician_id SERIAL PRIMARY KEY,
    name          TEXT NOT NULL
);

CREATE TABLE visits (
    visit_id      SERIAL PRIMARY KEY,
    customer_id   INT NOT NULL REFERENCES customers(customer_id),
    technician_id INT REFERENCES technicians(technician_id),
    visit_date    DATE NOT NULL,
    slot          TIME NOT NULL,                   -- 09:00 / 11:00 / 14:00 / 16:00
    appliance     TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'booked'
                  CHECK (status IN ('booked','confirmed','cancelled',
                                    'rescheduled','human_handoff','completed')),
    -- The same technician slot can never be booked twice:
    UNIQUE (technician_id, visit_date, slot)
);

CREATE TABLE waiting_list (
    waiting_id    SERIAL PRIMARY KEY,
    customer_id   INT NOT NULL REFERENCES customers(customer_id),
    appliance     TEXT NOT NULL,
    requested_on  DATE NOT NULL,
    position      INT NOT NULL                     -- fill freed slots in order
);

CREATE TABLE call_responses (                      -- every response is saved
    response_id   SERIAL PRIMARY KEY,
    visit_id      INT NOT NULL REFERENCES visits(visit_id),
    key_pressed   TEXT,                            -- '1' / '2' / '3' / '7' / NULL = no answer
    outcome       TEXT NOT NULL
                  CHECK (outcome IN ('confirmed','cancelled','reschedule',
                                     'no_answer','wrong_key','opt_out')),
    agent_reply   TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Demo query: tomorrow's schedule by technician
SELECT t.name AS technician, v.slot, c.name AS customer, v.appliance, v.status
FROM visits v
JOIN technicians t ON t.technician_id = v.technician_id
JOIN customers   c ON c.customer_id   = v.customer_id
WHERE v.visit_date = CURRENT_DATE + 1
  AND v.status IN ('confirmed', 'booked')
ORDER BY t.name, v.slot;
