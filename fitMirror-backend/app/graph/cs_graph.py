"""Customer-service LangGraph with a native tool-calling loop.

Topology: START -> agent -> (tools -> agent)* -> END
"""

from langgraph.graph import START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.graph.nodes.customer_agent import agent_node
from app.graph.state import FitMirrorState
from app.tools.customer_tool import CUSTOMER_TOOLS, CustomerServiceContext


def build_cs_graph():
    """Build the customer-service agent graph.

    Conversation history is loaded from the application's chat database for each
    request, so this graph intentionally does not add a second in-memory history.
    """

    builder = StateGraph(FitMirrorState, context_schema=CustomerServiceContext)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(tools=CUSTOMER_TOOLS))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")
    return builder.compile()
