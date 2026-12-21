from typing import Annotated, Any, TypedDict
import operator


class IncidentState(TypedDict, total=False):
    trace_id: str
    services: list[str]

    metrics: dict[str, dict[str, Any]]

    incident_analysis: str
    supervisor_decision: dict[str, Any]

    planning_analysis: str
    finops_analysis: str

    plans: list[dict[str, Any]]

    approval_required: list[dict[str, Any]]
    policy_approved_plan_ids: list[str]
    approval_decision: dict[str, Any]

    policy_blocked: list[dict[str, Any]]

    remediation_results: list[dict[str, Any]]
    verification_results: list[dict[str, Any]]
    verification_analysis: str

    results: list[dict[str, Any]]
    summary: str

    retry_count: int
    workflow_status: str
    error: str

    audit: Annotated[
        list[dict[str, Any]],
        operator.add,
    ]
