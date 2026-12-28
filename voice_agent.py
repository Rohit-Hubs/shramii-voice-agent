"""
Shramii assignment: Voice AI Agent (text simulation).

Three agents, connected as a graph (see graph.py for the LangGraph version):
  1. Calling agent  - press 1 confirm / 2 cancel / 3 reschedule.
                      Every response is saved, including no-answer and wrong key.
  2. Detail agent   - for confirm/reschedule: appliance problem, landmark,
                      preferred slot. Hindi or English free text -> structured JSON.
  3. Decision agent - builds tomorrow's technician schedule, fills freed slots
                      from the waiting list, sends unclear/urgent cases to a human,
                      one-line reason for every choice.

Plus a small RAG over faq.json: if the answer is not in the FAQ, say so and
hand off to a human instead of guessing.

No API key or database is needed to run this simulation:
    python3 voice_agent.py          # runs the 8 assignment test cases
    python3 voice_agent.py --demo   # runs tomorrow's 10 mock visits end to end

In production the detail extraction below is replaced by a LangChain model
call with structured output (same JSON schema), and the in-memory stores are
replaced by PostgreSQL + MongoDB (see schema.sql / mongo_examples.json).
The routing, safety and scheduling rules stay exactly as they are here.
"""

import json
import re
from pathlib import Path

HERE = Path(__file__).parent

# ---------------------------------------------------------------- mock data
# 10 visits booked for tomorrow, 3 technicians, waiting list of 4.
# All names/numbers are mock data, as the assignment requires.
TECHNICIANS = ["Tech-A (Ravi)", "Tech-B (Imran)", "Tech-C (Suresh)"]
SLOTS = ["09:00", "11:00", "14:00", "16:00"]

VISITS = [
    {"visit_id": f"V{i+1:02d}", "customer": name, "appliance": app,
     "technician": TECHNICIANS[i % 3], "slot": SLOTS[i % 4]}
    for i, (name, app) in enumerate([
        ("Asha Verma", "fridge"), ("Rahul Mehta", "washing machine"),
        ("Priya Nair", "AC"), ("Karan Singh", "geyser"),
        ("Meena Iyer", "fridge"), ("Arjun Patel", "microwave"),
        ("Sana Khan", "washing machine"), ("Vikram Rao", "AC"),
        ("Divya Menon", "TV"), ("Nikhil Das", "geyser"),
    ])
]

WAITING_LIST = [
    {"customer": "Farah Ali", "appliance": "fridge"},
    {"customer": "Gopal Reddy", "appliance": "AC"},
    {"customer": "Tina Bose", "appliance": "washing machine"},
    {"customer": "Manoj Kumar", "appliance": "microwave"},
]

# ------------------------------------------------------------- safety rules
URGENT_WORDS = ["burning smell", "smell of burning", "smoke", "sparks",
                "jalne ki smell", "dhuaan", "aag", "current lag", "shock"]
OPT_OUT_WORDS = ["do not call", "don't call", "stop calling",
                 "call mat karo", "dobara call nahi"]
VAGUE_TIME_WORDS = ["sometime", "maybe", "after lunch", "kabhi bhi",
                    "dekh lenge", "pata nahi"]

APPLIANCES = {
    "fridge": ["fridge", "refrigerator"],
    "washing machine": ["washing machine", "washer", "kapde dhone"],
    "AC": ["ac", "air conditioner", "air-conditioner"],
    "geyser": ["geyser", "water heater"],
    "microwave": ["microwave", "oven"],
    "TV": ["tv", "television"],
}
PROBLEMS = {
    "not cooling": ["not cooling", "thanda nahi", "cooling nahi"],
    "water leaking": ["leak", "paani gir", "paani aa raha"],
    "not starting": ["not starting", "start nahi", "chal nahi", "band hai"],
    "making noise": ["noise", "awaaz", "sound aa"],
    "burning smell": ["burning smell", "jalne ki smell", "smoke", "dhuaan"],
}
SLOT_WORDS = {
    "09:00": ["9", "morning", "subah"],
    "11:00": ["11", "late morning"],
    "14:00": ["2 pm", "14", "afternoon", "dopahar"],
    "16:00": ["4 pm", "16", "evening", "shaam"],
}
LANDMARK_HINTS = ["near", "opposite", "beside", "behind", "paas", "saamne",
                  "school", "temple", "mandir", "hospital", "market",
                  "bus stop", "metro", "petrol pump"]


def _contains(text, words):
    # Short words need word boundaries ("ac" must not match "actually").
    return any(re.search(r"\b" + re.escape(w) + r"\b", text) if len(w) <= 2
               else w in text for w in words)


# ---------------------------------------------------------- 1. calling agent
def calling_agent(key_press, free_text=""):
    """One call attempt. Returns the saved call response (always saved)."""
    text = (free_text or "").lower()
    if _contains(text, OPT_OUT_WORDS):
        return {"outcome": "opt_out", "key": key_press,
                "agent_reply": "Sorry for the disturbance. We will not call you again.",
                "next": "human", "reason": "Customer opted out of calls; remove from call list."}
    if key_press is None:
        return {"outcome": "no_answer", "key": None,
                "agent_reply": "(no answer - call ended)",
                "next": "retry_later", "reason": "No answer; retry once, then SMS/WhatsApp."}
    key = str(key_press).strip()
    replies = {
        "1": ("confirmed", "Thank you, your visit tomorrow is confirmed.", "detail_agent"),
        "2": ("cancelled", "Your visit is cancelled. Thank you for telling us.", "decision_agent"),
        "3": ("reschedule", "No problem, let us pick a new time.", "detail_agent"),
    }
    if key not in replies:
        return {"outcome": "wrong_key", "key": key,
                "agent_reply": "Sorry, that key is not valid. Press 1 to confirm, "
                               "2 to cancel, 3 to reschedule.",
                "next": "retry_once",
                "reason": f"Wrong key '{key}'; replay menu once, then human if repeated."}
    outcome, reply, nxt = replies[key]
    return {"outcome": outcome, "key": key, "agent_reply": reply, "next": nxt,
            "reason": f"Customer pressed {key} ({outcome})."}


# ----------------------------------------------------------- 2. detail agent
def detail_agent(free_text):
    """Hindi/English free text -> structured JSON (LangChain structured-output
    schema in production; deterministic rules here so it runs offline)."""
    text = (free_text or "").lower()
    result = {"appliance": None, "problem": None, "landmark": None,
              "preferred_slot": None, "urgent": False, "clear": True,
              "needs_human": False, "reason": ""}

    for appliance, words in APPLIANCES.items():
        if _contains(text, words):
            result["appliance"] = appliance
            break
    for problem, words in PROBLEMS.items():
        if _contains(text, words):
            result["problem"] = problem
            break
    for hint in LANDMARK_HINTS:
        if hint in text:
            # keep a short phrase around the hint as the landmark
            m = re.search(r"([a-z0-9 ]{0,25}" + re.escape(hint) + r"[a-z0-9 ]{0,25})", text)
            result["landmark"] = m.group(1).strip() if m else hint
            break
    for slot, words in SLOT_WORDS.items():
        if _contains(text, words):
            result["preferred_slot"] = slot
            break

    if _contains(text, URGENT_WORDS):
        result.update(urgent=True, needs_human=True, clear=False,
                      reason="Possible safety risk (burning/smoke/shock); "
                             "human must call now and advise switching off the appliance.")
    elif _contains(text, VAGUE_TIME_WORDS) and not result["preferred_slot"]:
        result.update(clear=False, needs_human=True,
                      reason="Preferred time is vague; human to agree an exact slot.")
    elif "not be home" in text or "ghar par nahi" in text or "nahi rahunga" in text:
        result.update(clear=False, needs_human=True,
                      reason="Customer confirmed, then said they will not be home; "
                             "human to reschedule.")
    else:
        result["reason"] = "Details extracted cleanly."
    return result


# ------------------------------------------------------------------ RAG / FAQ
def load_faq():
    return json.loads((HERE / "faq.json").read_text(encoding="utf-8"))


def rag_answer(question, faq=None):
    """Answer only from the FAQ. Unknown -> say so and hand off to a human."""
    faq = faq if faq is not None else load_faq()
    q = question.lower()
    best, best_score = None, 0
    for entry in faq:
        score = sum(1 for kw in entry["keywords"] if kw in q)
        if score > best_score:
            best, best_score = entry, score
    # Exact total repair cost is deliberately NOT in the FAQ: it is known only
    # after inspection, so the agent must not invent a number (test case 7).
    if best is None or best_score == 0 or best.get("human_only"):
        return {"answer": "I don't have that information. I will pass this to "
                          "our team and they will call you back.",
                "source": None, "needs_human": True,
                "reason": "Answer not in FAQ; do not guess, hand off to human."}
    return {"answer": best["answer"], "source": best["topic"],
            "needs_human": False, "reason": f"Answered from FAQ topic '{best['topic']}'."}


# --------------------------------------------------------- 3. decision agent
def decision_agent(visits, waiting_list):
    """
    visits: list of dicts with visit_id, customer, technician, slot,
            outcome (confirmed/cancelled/reschedule/no_answer/wrong_key/opt_out),
            optional details (from detail_agent) and requested_slot.
    Returns (schedule, decisions). A technician slot can never be booked twice:
    every (technician, slot) pair is claimed once in `taken` before assignment.
    """
    schedule, decisions, taken = [], [], set()

    def claim(tech, slot, customer, why):
        if (tech, slot) in taken:
            return False
        taken.add((tech, slot))
        schedule.append({"technician": tech, "slot": slot, "customer": customer})
        decisions.append({"customer": customer, "decision": f"{tech} at {slot}",
                          "reason": why})
        return True

    freed = []
    for v in visits:
        outcome, details = v.get("outcome"), v.get("details") or {}
        if details.get("needs_human") or outcome == "opt_out":
            decisions.append({"customer": v["customer"], "decision": "human handoff",
                              "reason": details.get("reason") or "Customer opted out of calls."})
            if outcome in ("cancelled", "reschedule", "opt_out"):
                freed.append((v["technician"], v["slot"]))
            continue
        if outcome == "confirmed":
            slot = details.get("preferred_slot") or v["slot"]
            if claim(v["technician"], slot, v["customer"],
                     "Confirmed visit kept with original technician."):
                if slot != v["slot"]:
                    freed.append((v["technician"], v["slot"]))
            else:
                decisions.append({"customer": v["customer"], "decision": "human handoff",
                                  "reason": f"Requested slot {slot} is already full; "
                                            "human to offer the next free slot."})
                freed.append((v["technician"], v["slot"]))
        elif outcome in ("cancelled", "reschedule"):
            freed.append((v["technician"], v["slot"]))
            decisions.append({"customer": v["customer"],
                              "decision": "slot freed" if outcome == "cancelled" else "to reschedule",
                              "reason": "Customer cancelled; slot released." if outcome == "cancelled" else "Customer asked to reschedule; slot released."})
        else:  # no_answer / wrong_key: keep slot for now, do not give it away yet
            decisions.append({"customer": v["customer"], "decision": "retry contact",
                              "reason": f"Outcome '{outcome}'; slot held until retry, not freed yet."})
            claim(v["technician"], v["slot"], v["customer"] + " (unconfirmed)",
                  "Slot held while we retry contact.")

    # Fill freed slots from the waiting list, in order.
    for customer in waiting_list:
        placed = False
        while freed and not placed:
            tech, slot = freed.pop(0)
            # A freed slot may since have been claimed by a confirmed visit
            # that moved; claim() refuses double-booking, so try the next.
            placed = claim(tech, slot, customer["customer"],
                           "Waiting-list customer filled a freed slot.")
        if not placed:
            decisions.append({"customer": customer["customer"],
                              "decision": "stays on waiting list",
                              "reason": "No freed slot left."})
    return sorted(schedule, key=lambda s: (s["technician"], s["slot"])), decisions


# ------------------------------------------------------------- 8 test cases
def run_test_cases():
    cases = []

    def add(n, behaviour, result):
        cases.append({"case": n, "customer_behaviour": behaviour, "result": result})

    add(1, "Presses 7", calling_agent("7"))
    add(2, "Does not answer", calling_agent(None))
    # Confirms, then changes mind in the detail step.
    call = calling_agent("1")
    add(3, 'Presses 1, then says "Actually, I will not be home"',
        {"call": call, "details": detail_agent("Actually, I will not be home")})
    add(4, 'Says "Come sometime after lunch, maybe"',
        {"details": detail_agent("Come sometime after lunch, maybe")})
    # Asks for a slot that is already full: two confirmed, same tech + slot.
    visits = [
        {"visit_id": "V01", "customer": "Asha Verma", "technician": TECHNICIANS[0],
         "slot": "09:00", "outcome": "confirmed", "details": {}},
        {"visit_id": "V02", "customer": "Rahul Mehta", "technician": TECHNICIANS[0],
         "slot": "11:00", "outcome": "confirmed",
         "details": {"preferred_slot": "09:00"}},
    ]
    schedule, decisions = decision_agent(visits, [])
    add(5, "Asks for a slot that is already full",
        {"schedule": schedule, "decisions": decisions})
    add(6, "Reports a burning smell from the appliance",
        {"details": detail_agent("There is a burning smell from the fridge")})
    add(7, 'Asks "How much will the repair cost?" (agent does not know)',
        {"rag": rag_answer("How much will the repair cost?")})
    add(8, 'Says "Do not call me again"',
        calling_agent(None, "Do not call me again"))
    return cases


def run_demo():
    """Tomorrow's 10 mock visits, end to end, then fill freed slots."""
    script = [  # (key press, free-text detail) per visit, mock customer replies
        ("1", "Fridge not cooling, near City School, morning 9 is fine"),
        ("2", ""),
        ("1", "AC se paani gir raha hai, metro ke paas, shaam 4 pm"),
        (None, ""),                                    # no answer
        ("3", "Washing machine start nahi ho rahi, opposite petrol pump, 11 baje"),
        ("1", "Microwave band hai, near temple, afternoon 2 pm"),
        ("7", ""),                                     # wrong key
        ("1", "AC not cooling, beside hospital, 9 morning"),
        ("2", ""),
        ("1", "Geyser se jalne ki smell aa rahi hai"),  # urgent -> human
    ]
    visits = []
    for visit, (key, text) in zip(VISITS, script):
        call = calling_agent(key, text)
        details = detail_agent(text) if call["next"] == "detail_agent" else {}
        visits.append({**visit, "outcome": call["outcome"], "call": call,
                       "details": details})
    schedule, decisions = decision_agent(visits, WAITING_LIST)
    return visits, schedule, decisions


if __name__ == "__main__":
    import sys
    if "--demo" in sys.argv:
        visits, schedule, decisions = run_demo()
        print("== Call responses (all saved) ==")
        for v in visits:
            print(f"{v['visit_id']} {v['customer']:<14} {v['call']['outcome']:<12} "
                  f"{v['call']['agent_reply']}")
            if v["details"]:
                print(f"     details: {json.dumps(v['details'], ensure_ascii=False)}")
        print("\n== Tomorrow's schedule by technician ==")
        for s in schedule:
            print(f"{s['technician']:<16} {s['slot']}  {s['customer']}")
        print("\n== Decisions (one-line reason each) ==")
        for d in decisions:
            print(f"{d['customer']:<28} {d['decision']:<22} {d['reason']}")
    else:
        for case in run_test_cases():
            print(f"\nCase {case['case']}: {case['customer_behaviour']}")
            print(json.dumps(case["result"], indent=2, ensure_ascii=False))
