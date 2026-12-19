import json
import logging
from typing import Any

from src.config import MIN_HA_REPLICAS
from src.mcp_client import call_mcp_tool
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def execute_remediations(
    state: IncidentState,
) -> dict[str, Any]:
    trace_id = state["trace_id"]
    decision = state.get(
        "approval_decision",
        {"approved": False},
    )

    human_approved = decision.get("approved") is True
    results: list[dict[str, Any]] = []
    audit = list(state.get("audit", []))

    for plan in state.get("plans", []):
        service = plan.get("service")

        if not plan.get("should_scale"):
            results.append(
                {
                    "service": service,
                    "status": plan.get("status"),
                    "action": "NO_ACTION",
                    "reason": plan.get(
                        "reason",
                        plan.get("error", "No remediation required."),
                    ),
                }
            )
            continue

        auto_approved = plan.get("finops_approved") is True

        if not auto_approved and not human_approved:
            results.append(
                {
                    "service": service,
                    "status": "FINOPS_REJECTED",
                    "action": "NOT_SCALED",
                    "reason": (
                        "Human approval was rejected or not granted."
                    ),
                    "hourly_cost_delta": plan.get(
                        "hourly_cost_delta"
                    ),
                }
            )
            continue

        target_replicas = int(plan["target_replicas"])

        if target_replicas < MIN_HA_REPLICAS:
            results.append(
                {
                    "service": service,
                    "status": "HA_POLICY_BLOCKED",
                    "action": "NOT_SCALED",
                    "reason": (
                        f"Target replicas cannot be below "
                        f"{MIN_HA_REPLICAS}."
                    ),
                }
            )
            continue

        arguments = {
            "service_name": service,
            "target_replicas": target_replicas,
        }

        try:
            scale_result = await call_mcp_tool(
                "scale_deployment",
                arguments,
                trace_id,
            )

            audit.append(
                {
                    "tool": "scale_deployment",
                    "args": arguments,
                    "output": scale_result,
                }
            )

            scale_text = (
                scale_result
                if isinstance(scale_result, str)
                else json.dumps(scale_result)
            )

            succeeded = (
                "SCALED" in scale_text.upper()
                or "K8S SCALED" in scale_text.upper()
            ) and "FAILED" not in scale_text.upper()

            results.append(
                {
                    "service": service,
                    "status": (
                        "SCALED" if succeeded else "SCALE_FAILED"
                    ),
                    "action": "SCALE",
                    "target_replicas": target_replicas,
                    "hourly_cost_delta": plan.get(
                        "hourly_cost_delta"
                    ),
                    "approval": (
                        "HUMAN"
                        if not auto_approved
                        else "AUTOMATIC"
                    ),
                    "output": scale_result,
                }
            )

        except Exception as exc:
            logger.exception(
                "Scaling failed for %s",
                service,
            )

            results.append(
                {
                    "service": service,
                    "status": "SCALE_FAILED",
                    "action": "SCALE",
                    "error": str(exc),
                }
            )

    return {
        "results": results,
        "audit": audit,
    }


