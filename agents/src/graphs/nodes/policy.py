
from src.agents.policy import PolicyAgent
from src.metrics import FINOPS_BLOCKED_TOTAL
from src.policies.approval import get_plan_id
from src.state import IncidentState


policy_agent = PolicyAgent()


async def policy_check(
    state: IncidentState,
) -> dict:
    result = policy_agent.evaluate(
        state.get("plans", [])
    )

    approval_required = result["approval_required"]
    approved_for_execution = result["approved_for_execution"]

    policy_approved_plan_ids = [
        get_plan_id(plan)
        for plan in approved_for_execution
    ]

    if approval_required:
        FINOPS_BLOCKED_TOTAL.inc(
            len(approval_required)
        )

    approval_decision = {}

    if not approval_required:
        approval_decision = {
            "approved": True,
            "human_reviewed": False,
            "decision": "AUTO_APPROVED",
            "reason": (
                "All proposed remediation actions passed "
                "deterministic policy and FinOps checks."
            ),
        }

    audit = [{
        "agent": "policy_agent",
        "approved_for_execution": approved_for_execution,
        "policy_approved_plan_ids": policy_approved_plan_ids,
        "approval_required": approval_required,
        "blocked": result["blocked"],
        "decision": (
            "HUMAN_APPROVAL_REQUIRED"
            if approval_required
            else "AUTO_APPROVED"
        ),
    }]

    return {
        "approval_required": approval_required,
        "policy_approved_plan_ids": policy_approved_plan_ids,
        "policy_blocked": result["blocked"],
        "approval_decision": approval_decision,
        "audit": audit,
    }


