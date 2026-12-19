from typing import Any

from langgraph.types import interrupt

from src.metrics import HUMAN_APPROVALS_TOTAL
from src.config import MAX_AUTO_APPROVE_COST
from src.state import IncidentState


async def approval_gate(
    state: IncidentState,
) -> dict[str, Any]:
    pending = state.get("approval_required", [])

    if not pending:
        return {
            "approval_decision": {
                "approved": False,
                "human_reviewed": False,
            }
        }

    approval_request = {
        "type": "FINOPS_HUMAN_APPROVAL",
        "trace_id": state["trace_id"],
        "message": (
            "One or more remediation actions exceed the automatic "
            "FinOps approval limit. Human approval is required."
        ),
        "policy_limit": MAX_AUTO_APPROVE_COST,
        "pending_approvals": pending,
    }

    decision = interrupt(approval_request)

    if not isinstance(decision, dict):
        decision = {"approved": False}

    approved = decision.get("approved") is True

    HUMAN_APPROVALS_TOTAL.labels(
        decision="approved" if approved else "rejected"
    ).inc()

    return {
        "approval_decision": {
            "approved": approved,
            "human_reviewed": True,
            "reviewed_by": decision.get("reviewed_by", "human"),
            "comment": decision.get("comment", ""),
        }
    }


