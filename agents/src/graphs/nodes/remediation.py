
import logging

from src.config import MIN_HA_REPLICAS
from src.mcp_client import call_mcp_tool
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
    human_approved = decision.get("approved") is True

    results = []
    audit = []

    blocked_services = {
        item.get("service")
        for item in state.get("policy_blocked", [])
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

        if service in blocked_services:
            results.append({
                "service": service,
                "status": "POLICY_BLOCKED",
                "action": "NOT_SCALED",
                "reason": "Policy validation failed.",
            })
            continue

        automatic = (
            plan.get("finops_approved") is True
            and plan.get("replica_delta", 0) > 0
            and plan.get("hourly_cost_delta") is not None
            and 0 <= float(plan["hourly_cost_delta"])
            <= float(plan.get("policy_limit", 300.0))
        )

        if not automatic and not human_approved:
            results.append({
                "service": service,
                "status": "FINOPS_REJECTED",
                "action": "NOT_SCALED",
                "reason": "Human approval was not granted.",
            })
            continue

        try:
            target = int(plan["target_replicas"])
            current_replicas = target - int(
                plan.get("replica_delta", 0)
            )

            if target < MIN_HA_REPLICAS:
                results.append({
                    "service": service,
                    "status": "HA_POLICY_BLOCKED",
                    "action": "NOT_SCALED",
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
                    "reason": "Target replica count is outside safety limits.",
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
            })

            if mcp_result_failed(result):
                results.append({
                    "service": service,
                    "status": "SCALE_FAILED",
                    "action": "SCALE",
                    "target_replicas": target,
                    "output": result,
                    "reason": "MCP scaling operation returned an error.",
                })
                continue

            results.append({
                "service": service,
                "status": "SCALE_REQUESTED",
                "action": "SCALE",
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
                "error": str(exc),
            })

    return {
        "remediation_results": results,
        "audit": audit,
    }
