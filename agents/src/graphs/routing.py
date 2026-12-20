from typing import Any


def supervisor_route(state: dict[str, Any]) -> str:
    plans = state.get("plans", [])

    actionable = [
        plan
        for plan in plans
        if plan.get("should_scale") is True
    ]

    if actionable:
        return "policy_check"

    return "summarize_incident"


def remediation_route(state: dict[str, Any]) -> str:
    results = state.get("remediation_results", [])

    if not results:
        return "summarize_incident"

    executed = [
        item
        for item in results
        if item.get("action") == "SCALE"
        and item.get("status") == "SCALE_REQUESTED"
    ]

    if executed:
        return "verify_remediations"

    return "summarize_incident"


