from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph

from src.graphs.nodes.inspection import inspect_services
from src.graphs.nodes.analysis import analyze_incident
from src.graphs.nodes.supervisor import coordinate_agents
from src.graphs.nodes.planning import calculate_plans
from src.graphs.nodes.policy import policy_check
from src.graphs.nodes.approval import approval_gate
from src.graphs.nodes.remediation import execute_remediations
from src.graphs.nodes.verification import verify_remediations
from src.graphs.nodes.summary import summarize_incident
from src.graphs.routing import (
    supervisor_route,
    remediation_route,
)
from src.state import IncidentState


def build_graph(
    checkpointer_instance: AsyncPostgresSaver,
):
    builder = StateGraph(IncidentState)

    builder.add_node("inspect_services", inspect_services)
    builder.add_node("incident_analyzer", analyze_incident)
    builder.add_node("supervisor", coordinate_agents)
    builder.add_node("calculate_plans", calculate_plans)
    builder.add_node("policy_check", policy_check)
    builder.add_node("approval_gate", approval_gate)
    builder.add_node("execute_remediations", execute_remediations)
    builder.add_node("verify_remediations", verify_remediations)
    builder.add_node("summarize_incident", summarize_incident)

    builder.add_edge(START, "inspect_services")
    builder.add_edge("inspect_services", "incident_analyzer")
    builder.add_edge("incident_analyzer", "supervisor")
    builder.add_edge("supervisor", "calculate_plans")

    builder.add_conditional_edges(
        "calculate_plans",
        supervisor_route,
        {
            "policy_check": "policy_check",
            "summarize_incident": "summarize_incident",
        },
    )

    builder.add_conditional_edges(
        "policy_check",
        lambda state: (
            "approval_gate"
            if state.get("approval_required")
            else "execute_remediations"
        ),
        {
            "approval_gate": "approval_gate",
            "execute_remediations": "execute_remediations",
        },
    )

    builder.add_edge("approval_gate", "execute_remediations")

    builder.add_conditional_edges(
        "execute_remediations",
        remediation_route,
        {
            "verify_remediations": "verify_remediations",
            "summarize_incident": "summarize_incident",
        },
    )

    builder.add_edge("verify_remediations", "summarize_incident")
    builder.add_edge("summarize_incident", END)

    return builder.compile(
        checkpointer=checkpointer_instance
    )


