import logging

from src.config import MAX_AUTO_APPROVE_COST
from src.mcp_client import call_mcp_tool
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def calculate_plans(
    state: IncidentState,
) -> dict:
    trace_id = state["trace_id"]
    plans = []
    audit = []

    for service, metric in state.get("metrics", {}).items():
        if metric.get("error"):
            plans.append({
                "service": service,
                "status": "UNKNOWN_SERVICE",
                "should_scale": False,
                "error": metric["error"],
                "reason": "Metrics unavailable.",
            })
            continue

        status = str(
            metric.get("status", "UNKNOWN")
        ).upper()

        if status == "HEALTHY":
            plans.append({
                "service": service,
                "status": status,
                "should_scale": False,
                "reason": "Service is healthy.",
            })
            continue

        if status == "CRITICAL":
            replica_delta = 2
        elif status == "UNDERUTILIZED":
            replica_delta = -2
        else:
            plans.append({
                "service": service,
                "status": status,
                "should_scale": False,
                "reason": "No supported automatic remediation rule.",
            })
            continue

        arguments = {
            "service_name": service,
            "replica_delta": replica_delta,
        }

        try:
            cost = await call_mcp_tool(
                "calculate_remediation_cost",
                arguments,
                trace_id,
            )

            audit.append({
                "agent": "finops_policy",
                "tool": "calculate_remediation_cost",
                "args": arguments,
                "output": cost,
            })

            if not isinstance(cost, dict):
                plans.append({
                    "service": service,
                    "status": status,
                    "should_scale": False,
                    "error": "Invalid MCP cost response.",
                })
                continue

            target = cost.get("target_replicas")

            if target is None or cost.get("error"):
                plans.append({
                    "service": service,
                    "status": status,
                    "should_scale": False,
                    "reason": cost.get(
                        "reason",
                        cost.get(
                            "error",
                            "MCP rejected remediation.",
                        ),
                    ),
                    "cost": cost,
                })
                continue

            plans.append({
                "service": service,
                "status": status,
                "should_scale": True,
                "replica_delta": replica_delta,
                "target_replicas": int(target),
                "hourly_cost_delta": cost.get(
                    "hourly_cost_delta",
                    0,
                ),
                "new_total_hourly_cost": cost.get(
                    "new_total_hourly_cost"
                ),
                "finops_approved": (
                    cost.get("finops_approved") is True
                ),
                "policy_limit": cost.get(
                    "policy_limit",
                    MAX_AUTO_APPROVE_COST,
                ),
                "cost": cost,
            })

        except Exception as exc:
            logger.exception(
                "Cost calculation failed for %s",
                service,
            )

            plans.append({
                "service": service,
                "status": status,
                "should_scale": False,
                "error": str(exc),
            })

    return {
        "plans": plans,
        "planning_analysis": (
            "Remediation plans generated using deterministic "
            "service metrics and MCP cost calculations."
        ),
        "finops_analysis": (
            "FinOps decisions use MCP cost calculations and "
            "deterministic approval policies."
        ),
        "audit": audit,
    }


