from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.graph.state import FitMirrorState


def build_cs_graph():
    from app.graph.nodes.pipeline_nodes import (
        ask_missing_node,
        chat_reply_node,
        check_profile_node,
        intent_router_node,
        rag_reply_node,
    )

    g = StateGraph(FitMirrorState)
    g.add_node("intent_router", intent_router_node)
    g.add_node("check_profile", check_profile_node)
    g.add_node("ask_missing", ask_missing_node)
    g.add_node("rag_reply", rag_reply_node)
    g.add_node("chat_reply", chat_reply_node)

    g.add_edge(START, "intent_router")

    def route_intent(state: FitMirrorState) -> str:
        intent = state.get("intent", "chat")
        if intent == "tryon":
            return "check_profile"
        if intent == "faq":
            return "rag_reply"
        return "chat_reply"

    g.add_conditional_edges("intent_router", route_intent, {
        "check_profile": "check_profile",
        "rag_reply": "rag_reply",
        "chat_reply": "chat_reply",
    })

    def route_profile(state: FitMirrorState) -> str:
        if state.get("missing_fields"):
            return "ask_missing"
        return "chat_reply"

    g.add_conditional_edges("check_profile", route_profile, {
        "ask_missing": "ask_missing",
        "chat_reply": "chat_reply",
    })

    g.add_edge("ask_missing", END)
    g.add_edge("rag_reply", END)
    g.add_edge("chat_reply", END)

    return g.compile(checkpointer=MemorySaver())
