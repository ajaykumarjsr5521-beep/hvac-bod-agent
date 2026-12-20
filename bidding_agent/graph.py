"""LangGraph wiring.

context -> load_estimation <-> critic_load -> system_selection
        -> (cost || timeline) -> generate_bod <-> critic_bod -> END

A rejected output is sent back to its node with the critic's feedback, up to
CRITIC_MAX_RETRIES extra attempts. After that, the last version moves on and
the unresolved issues are recorded in critic_log (and shown in the report).
Rendering the Word file happens after the graph, in the service layer.
"""
from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from bidding_agent.llm import LLMClient
from bidding_agent.nodes import Nodes
from bidding_agent.state import BODState
from config import get_settings


def _route(stage: str, next_node: str, max_retries: int):
    def decide(state: BODState) -> str:
        if state.get(f"{stage}_approved"):
            return next_node
        if state.get(f"{stage}_attempts", 0) > max_retries:
            return next_node  # give up gracefully; issues stay in critic_log
        return "load_estimation" if stage == "load" else "generate_bod"

    return decide


def build_graph(llm: LLMClient, max_retries: int | None = None):
    max_retries = get_settings().critic_max_retries if max_retries is None else max_retries
    n = Nodes(llm)
    g = StateGraph(BODState)

    g.add_node("context", n.context)
    g.add_node("load_estimation", n.load_estimation)
    g.add_node("critic_load", n.critic_load)
    g.add_node("system_selection", n.system_selection)
    g.add_node("cost", n.cost)
    g.add_node("timeline", n.timeline)
    g.add_node("generate_bod", n.generate_bod)
    g.add_node("critic_bod", n.critic_bod)

    g.add_edge(START, "context")
    g.add_edge("context", "load_estimation")
    g.add_edge("load_estimation", "critic_load")
    g.add_conditional_edges("critic_load", _route("load", "system_selection", max_retries),
                            ["load_estimation", "system_selection"])
    # Fan out: cost and timeline run in the same super-step.
    g.add_edge("system_selection", "cost")
    g.add_edge("system_selection", "timeline")
    # Join: generate_bod waits for both.
    g.add_edge(["cost", "timeline"], "generate_bod")
    g.add_edge("generate_bod", "critic_bod")
    g.add_conditional_edges("critic_bod", _route("bod", END, max_retries), ["generate_bod", END])

    return g.compile()


def run_bidding_agent(llm: LLMClient, project: dict[str, Any], company: dict[str, Any]) -> BODState:
    graph = build_graph(llm)
    return graph.invoke({"project": project, "company": company, "critic_log": []},
                        config={"recursion_limit": 40})
