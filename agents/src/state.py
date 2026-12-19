from typing import Any, TypedDict


class IncidentState(TypedDict, total=False):
    trace_id: str
    services: list[str]

    metrics: dict[str, dict[str, Any]]

    incident_analysis: str
    root_cause_analysis: str
    planning_analysis: str

    plans: list[dict[str, Any]]

    approval_required: list[dict[str, Any]]
    approval_decision: dict[str, Any]

    audit: list[dict[str, Any]]

    results: list[dict[str, Any]]

    summary: str


