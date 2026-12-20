from langgraph.types import interrupt

from src.config import MAX_AUTO_APPROVE_COST
from src.metrics import HUMAN_APPROVALS_TOTAL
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
            }
        }

    approval_request = {
        "type": "FINOPS_HUMAN_APPROVAL",
        "trace_id": state["trace_id"],
        "message": (
            "One or more remediation actions require human approval."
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

    result = {
        "approved": approved,
        "human_reviewed": True,
        "reviewed_by": decision.get("reviewed_by", "human"),
        "comment": decision.get("comment", ""),
    }

    return {
        "approval_decision": result,
        "audit": [{
            "agent": "policy_agent",
            "event": "human_approval",
            "decision": result,
        }],
    }


