from langgraph.types import interrupt

from src.config import MAX_AUTO_APPROVE_COST
from src.metrics import HUMAN_APPROVALS_TOTAL
from src.policies.approval import get_plan_id
from src.state import IncidentState


async def approval_gate(
    state: IncidentState,
) -> dict:
    pending = state.get("approval_required", [])

    if not pending:
        return {
            "approval_decision": {
                "approved": True,
                "human_reviewed": False,
                "approved_plan_ids": [],
                "rejected_plan_ids": [],
                "decisions": {},
            }
        }

    plans_by_id = {}

    for plan in pending:
        plan_id = plan.get("plan_id") or get_plan_id(plan)
        plans_by_id[plan_id] = {
            **plan,
            "plan_id": plan_id,
        }

    plan_ids = list(plans_by_id)
    decisions = {}

    for index, plan_id in enumerate(plan_ids):
        if plan_id in decisions:
            continue

        plan = plans_by_id[plan_id]
        remaining_plan_ids = plan_ids[index:]

        approval_request = {
            "type": "FINOPS_HUMAN_APPROVAL",
            "trace_id": state["trace_id"],
            "plan_id": plan_id,
            "service": plan.get("service"),
            "message": (
                f"Review remediation for {plan.get('service')}. "
                "Approve or reject this exact plan."
            ),
            "policy_limit": MAX_AUTO_APPROVE_COST,
            "plan": plan,
            "pending_plan_ids": remaining_plan_ids,
            "pending_approvals": [
                plans_by_id[item]
                for item in remaining_plan_ids
            ],
        }

        response = interrupt(approval_request)

        if not isinstance(response, dict):
            response = {}

        supplied_decisions = response.get("decisions", {})

        if isinstance(supplied_decisions, dict):
            for supplied_id, supplied_value in supplied_decisions.items():
                if supplied_id not in plans_by_id:
                    continue

                if isinstance(supplied_value, bool):
                    decision_value = supplied_value
                    reviewed_by = response.get(
                        "reviewed_by",
                        "human",
                    )
                    comment = response.get("comment", "")
                elif isinstance(supplied_value, dict):
                    decision_value = supplied_value.get(
                        "approved"
                    )
                    reviewed_by = supplied_value.get(
                        "reviewed_by",
                        response.get("reviewed_by", "human"),
                    )
                    comment = supplied_value.get(
                        "comment",
                        response.get("comment", ""),
                    )
                else:
                    continue

                if not isinstance(decision_value, bool):
                    continue

                decisions[supplied_id] = {
                    "approved": decision_value,
                    "reviewed_by": reviewed_by,
                    "comment": comment,
                }

        if plan_id not in decisions:
            legacy_approved = response.get("approved")
            legacy_ids = response.get(
                "approved_plan_ids",
                [],
            )
            legacy_rejected_ids = response.get(
                "rejected_plan_ids",
                [],
            )

            if not isinstance(legacy_ids, list):
                legacy_ids = []

            if not isinstance(legacy_rejected_ids, list):
                legacy_rejected_ids = []

            if (
                legacy_approved is True
                and plan_id in legacy_ids
            ):
                decisions[plan_id] = {
                    "approved": True,
                    "reviewed_by": response.get(
                        "reviewed_by",
                        "human",
                    ),
                    "comment": response.get("comment", ""),
                }

            elif (
                legacy_approved is False
                and plan_id in legacy_rejected_ids
            ):
                decisions[plan_id] = {
                    "approved": False,
                    "reviewed_by": response.get(
                        "reviewed_by",
                        "human",
                    ),
                    "comment": response.get("comment", ""),
                }

            elif (
                legacy_approved is False
                and not legacy_rejected_ids
                and plan_id in legacy_ids
            ):
                decisions[plan_id] = {
                    "approved": False,
                    "reviewed_by": response.get(
                        "reviewed_by",
                        "human",
                    ),
                    "comment": response.get("comment", ""),
                }

    approved_plan_ids = [
        plan_id
        for plan_id in plan_ids
        if decisions.get(plan_id, {}).get("approved") is True
    ]

    rejected_plan_ids = [
        plan_id
        for plan_id in plan_ids
        if decisions.get(plan_id, {}).get("approved") is False
    ]

    for decision in decisions.values():
        HUMAN_APPROVALS_TOTAL.labels(
            decision=(
                "approved"
                if decision["approved"]
                else "rejected"
            )
        ).inc()

    result = {
        "approved": bool(approved_plan_ids),
        "human_reviewed": True,
        "approved_plan_ids": approved_plan_ids,
        "rejected_plan_ids": rejected_plan_ids,
        "decisions": decisions,
        "reviewed_by": "multiple",
    }

    return {
        "approval_decision": result,
        "audit": [{
            "agent": "policy_agent",
            "event": "human_approval",
            "decision": result,
        }],
    }


