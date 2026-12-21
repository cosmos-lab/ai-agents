
import logging

from src.config import MIN_HA_REPLICAS
from src.mcp_client import call_mcp_tool
from src.policies.approval import (
    get_plan_id,
    requires_human_approval,
)
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


def mcp_result_failed(result) -> bool:
    if isinstance(result, dict):
        if result.get("error"):
            return True

        if result.get("success") is False:
            return True

        status = str(result.get("status", "")).upper()

        if status in {"ERROR", "FAILED", "REJECTED"}:
            return True

        return False

    if isinstance(result, str):
        normalized = result.strip().lower()

        return normalized.startswith((
            "error:",
            "failed:",
            "rejected:",
        ))

    return True


async def execute_remediations(
    state: IncidentState,
) -> dict:
    trace_id = state["trace_id"]
    decision = state.get("approval_decision", {})

    policy_approved_plan_ids = set(
        state.get("policy_approved_plan_ids", [])
    )

    human_approved_plan_ids = set(
        decision.get("approved_plan_ids", [])
    )

    results = []
    audit = []

    blocked_plans = {
        get_plan_id(item): item
        for item in state.get("policy_blocked", [])
        if item.get("should_scale") is True
    }

    for plan in state.get("plans", []):
        service = plan.get("service")

        if not plan.get("should_scale"):
            results.append({
                "service": service,
                "status": plan.get("status", "NO_ACTION"),
                "action": "NO_ACTION",
                "reason": plan.get(
                    "reason",
                    plan.get("error", "No remediation required."),
                ),
            })
            continue

        plan_id = get_plan_id(plan)

        if plan_id not in policy_approved_plan_ids:
            blocked_plan = blocked_plans.get(plan_id, {})

            results.append({
                "service": service,
                "status": "POLICY_BLOCKED",
                "action": "NOT_SCALED",
                "plan_id": plan_id,
                "reason": blocked_plan.get(
                    "policy_reason",
                    "Plan did not pass deterministic policy validation.",
                ),
            })
            continue

        automatic = not requires_human_approval(plan)

        if (
            not automatic
            and plan_id not in human_approved_plan_ids
        ):
            results.append({
                "service": service,
                "status": "FINOPS_REJECTED",
                "action": "NOT_SCALED",
                "plan_id": plan_id,
                "reason": (
                    "This exact remediation plan was not "
                    "explicitly approved by a human."
                ),
            })
            continue

        try:
            target = int(plan["target_replicas"])
            replica_delta = int(plan.get("replica_delta", 0))

            current_replicas = target - replica_delta

            if target < MIN_HA_REPLICAS:
                results.append({
                    "service": service,
                    "status": "HA_POLICY_BLOCKED",
                    "action": "NOT_SCALED",
                    "plan_id": plan_id,
                    "reason": (
                        f"Minimum replicas policy is "
                        f"{MIN_HA_REPLICAS}."
                    ),
                })
                continue

            if target <= 0 or target > 1000:
                results.append({
                    "service": service,
                    "status": "POLICY_BLOCKED",
                    "action": "NOT_SCALED",
                    "plan_id": plan_id,
                    "reason": (
                        "Target replica count is outside safety limits."
                    ),
                })
                continue

            arguments = {
                "service_name": service,
                "target_replicas": target,
            }

            result = await call_mcp_tool(
                "scale_deployment",
                arguments,
                trace_id,
            )

            audit.append({
                "agent": "remediation_agent",
                "tool": "scale_deployment",
                "args": arguments,
                "output": result,
                "plan_id": plan_id,
            })

            if mcp_result_failed(result):
                results.append({
                    "service": service,
                    "status": "SCALE_FAILED",
                    "action": "SCALE",
                    "plan_id": plan_id,
                    "target_replicas": target,
                    "output": result,
                    "reason": (
                        "MCP scaling operation returned an error."
                    ),
                })
                continue

            results.append({
                "service": service,
                "status": "SCALE_REQUESTED",
                "action": "SCALE",
                "plan_id": plan_id,
                "current_replicas": current_replicas,
                "target_replicas": target,
                "hourly_cost_delta": plan.get(
                    "hourly_cost_delta"
                ),
                "approval": (
                    "AUTOMATIC" if automatic else "HUMAN"
                ),
                "output": result,
            })

        except Exception as exc:
            logger.exception(
                "Scaling failed for %s",
                service,
            )

            results.append({
                "service": service,
                "status": "SCALE_FAILED",
                "action": "SCALE",
                "plan_id": plan_id,
                "error": str(exc),
            })

    return {
        "remediation_results": results,
        "audit": audit,
    }


