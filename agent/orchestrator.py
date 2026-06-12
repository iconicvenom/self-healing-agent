from langgraph.graph import END, StateGraph

from agent.state import AgentState
from agent.tools import (
    diagnose_failure_tool,
    fetch_file_tool,
    fetch_logs_tool,
    generate_fix_tool,
    open_pr_tool,
    post_slack_tool,
)


def check_error(state: AgentState) -> str:
    return "end" if state.get("error") else "continue"


def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("fetch_logs", fetch_logs_tool)
    graph.add_node("diagnose", diagnose_failure_tool)
    graph.add_node("fetch_file", fetch_file_tool)
    graph.add_node("generate_fix", generate_fix_tool)
    graph.add_node("open_pr", open_pr_tool)
    graph.add_node("post_slack", post_slack_tool)

    graph.set_entry_point("fetch_logs")

    graph.add_conditional_edges(
        "fetch_logs", check_error, {"continue": "diagnose", "end": END}
    )
    graph.add_conditional_edges(
        "diagnose", check_error, {"continue": "fetch_file", "end": END}
    )
    graph.add_conditional_edges(
        "fetch_file", check_error, {"continue": "generate_fix", "end": END}
    )
    graph.add_conditional_edges(
        "generate_fix", check_error, {"continue": "open_pr", "end": END}
    )
    graph.add_conditional_edges(
        "open_pr", check_error, {"continue": "post_slack", "end": END}
    )
    graph.add_edge("post_slack", END)

    return graph.compile()


agent = build_graph()
