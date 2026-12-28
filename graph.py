"""
LangGraph wiring for the three agents, with LangChain structured output
and LangSmith tracing.

    pip install -r requirements.txt
    export LANGSMITH_API_KEY=...        # for traces (one success, one failure)
    export LANGSMITH_TRACING=true
    python3 graph.py

The graph state is one customer's visit. Conditional routing:
    calling -> detail   (confirmed / reschedule)
    calling -> decision (cancelled)
    calling -> human    (opt-out, or wrong key twice)
    detail  -> decision (details clear)
    detail  -> human    (urgent / vague / will not be home)

If LangGraph is not installed, voice_agent.py runs the same nodes in the
same order, so the demo never depends on a network or an API key.
"""

from typing import TypedDict

from voice_agent import calling_agent, decision_agent, detail_agent


class VisitState(TypedDict, total=False):
    visit: dict          # visit_id, customer, technician, slot
    key_press: str       # what the customer pressed (None = no answer)
    free_text: str       # what the customer said (Hindi or English)
    call: dict           # saved call response
    details: dict        # structured JSON from the detail agent
    route: str           # next node, chosen by conditional routing


def calling_node(state: VisitState) -> VisitState:
    call = calling_agent(state.get("key_press"), state.get("free_text", ""))
    route = {"detail_agent": "detail", "decision_agent": "decision",
             "human": "human"}.get(call["next"], "human")
    # no_answer / wrong_key: one retry in production, then human.
    return {**state, "call": call, "route": route}


def detail_node(state: VisitState) -> VisitState:
    # Production: LangChain model call with structured output, same schema:
    #   from langchain_openai import ChatOpenAI
    #   from pydantic import BaseModel
    #   class Details(BaseModel):
    #       appliance: str | None; problem: str | None
    #       landmark: str | None; preferred_slot: str | None; urgent: bool
    #   llm.with_structured_output(Details).invoke(prompt + state["free_text"])
    # The offline rules in detail_agent() return the identical JSON shape.
    details = detail_agent(state.get("free_text", ""))
    return {**state, "details": details,
            "route": "human" if details["needs_human"] else "decision"}


def decision_node(state: VisitState) -> VisitState:
    visit = {**state["visit"], "outcome": state["call"]["outcome"],
             "details": state.get("details", {})}
    schedule, decisions = decision_agent([visit], [])
    return {**state, "schedule": schedule, "decisions": decisions, "route": "end"}


def human_node(state: VisitState) -> VisitState:
    reason = (state.get("details") or state.get("call") or {}).get("reason", "")
    return {**state, "handoff": {"customer": state["visit"]["customer"],
                                  "reason": reason,
                                  "transcript_saved_to": "MongoDB: call_transcripts"},
            "route": "end"}


def build_graph():
    from langgraph.graph import END, StateGraph

    graph = StateGraph(VisitState)
    graph.add_node("calling", calling_node)
    graph.add_node("detail", detail_node)
    graph.add_node("decision", decision_node)
    graph.add_node("human", human_node)
    graph.set_entry_point("calling")
    graph.add_conditional_edges("calling", lambda s: s["route"],
                                {"detail": "detail", "decision": "decision",
                                 "human": "human"})
    graph.add_conditional_edges("detail", lambda s: s["route"],
                                {"decision": "decision", "human": "human"})
    graph.add_edge("decision", END)
    graph.add_edge("human", END)
    return graph.compile()


if __name__ == "__main__":
    try:
        app = build_graph()
        run = lambda state: app.invoke(state)          # noqa: E731
        print("LangGraph installed: running the compiled graph.")
    except ImportError:
        print("LangGraph not installed: running the same nodes in order "
              "(pip install -r requirements.txt for the graph).")

        def run(state):
            state = calling_node(state)
            if state["route"] == "detail":
                state = detail_node(state)
            return decision_node(state) if state["route"] == "decision" \
                else human_node(state)

    examples = [
        {"visit": {"visit_id": "V01", "customer": "Asha Verma",
                   "technician": "Tech-A (Ravi)", "slot": "09:00"},
         "key_press": "1",
         "free_text": "Fridge not cooling, near City School, morning 9"},
        {"visit": {"visit_id": "V10", "customer": "Nikhil Das",
                   "technician": "Tech-A (Ravi)", "slot": "11:00"},
         "key_press": "1",
         "free_text": "Geyser se jalne ki smell aa rahi hai"},
    ]
    for example in examples:
        result = run(example)
        print(result["visit"]["customer"], "->", result["route"],
              "|", result.get("handoff") or result.get("decisions"))
