from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph

from src.nodes.approval import approval_gate
from src.nodes.inspection import inspect_services
from src.nodes.analysis import analyze_incident
from src.nodes.planning import calculate_plans
from src.nodes.remediation import execute_remediations
from src.nodes.summary import summarize_incident
from src.state import IncidentState


def build_graph(checkpointer_instance: AsyncPostgresSaver):
    builder = StateGraph(IncidentState)

    builder.add_node(
        "inspect_services",
        inspect_services,
    )

    builder.add_node(
        "analyze_incident",
        analyze_incident,
    )

    builder.add_node(
        "calculate_plans",
        calculate_plans,
    )

    builder.add_node(
        "approval_gate",
        approval_gate,
    )

    builder.add_node(
        "execute_remediations",
        execute_remediations,
    )

    builder.add_node(
        "summarize_incident",
        summarize_incident,
    )

    builder.add_edge(
        START,
        "inspect_services",
    )

    builder.add_edge(
        "inspect_services",
        "analyze_incident",
    )

    builder.add_edge(
        "analyze_incident",
        "calculate_plans",
    )

    builder.add_edge(
        "calculate_plans",
        "approval_gate",
    )

    builder.add_edge(
        "approval_gate",
        "execute_remediations",
    )

    builder.add_edge(
        "execute_remediations",
        "summarize_incident",
    )

    builder.add_edge(
        "summarize_incident",
        END,
    )

    return builder.compile(
        checkpointer=checkpointer_instance
    )
