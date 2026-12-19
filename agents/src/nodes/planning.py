import json
import logging
from typing import Any

from src.config import MAX_AUTO_APPROVE_COST
from src.metrics import FINOPS_BLOCKED_TOTAL
from src.mcp_client import call_mcp_tool
from src.llm import remediation_planner_llm
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def calculate_plans(
    state: IncidentState,
) -> dict[str, Any]:
    trace_id = state["trace_id"]

    plans: list[dict[str, Any]] = []

    audit = list(state.get("audit", []))

    for service, metric in state.get("metrics", {}).items():

        if metric.get("error"):
            plans.append(
                {
                    "service": service,
                    "status": "UNKNOWN_SERVICE",
                    "error": metric["error"],
                    "should_scale": False,
                }
            )
            continue

        status = metric.get("status")

        if status == "HEALTHY":
            plans.append(
                {
                    "service": service,
                    "status": "HEALTHY",
                    "should_scale": False,
                    "reason": (
                        "Service is healthy. "
                        "No remediation required."
                    ),
                }
            )
            continue

        if status == "CRITICAL":
            replica_delta = 2

        elif status == "UNDERUTILIZED":
            replica_delta = -2

        else:
            plans.append(
                {
                    "service": service,
                    "status": status or "UNKNOWN",
                    "should_scale": False,
                    "reason": (
                        "No supported remediation rule "
                        "for this status."
                    ),
                }
            )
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

            audit.append(
                {
                    "tool": "calculate_remediation_cost",
                    "args": arguments,
                    "output": cost,
                }
            )

            if not isinstance(cost, dict):
                plans.append(
                    {
                        "service": service,
                        "status": status,
                        "should_scale": False,
                        "error": "Invalid cost calculation response.",
                    }
                )
                continue

            if cost.get("error"):
                plans.append(
                    {
                        "service": service,
                        "status": status,
                        "should_scale": False,
                        "error": cost["error"],
                    }
                )
                continue

            target_replicas = cost.get("target_replicas")

            if target_replicas is None:
                plans.append(
                    {
                        "service": service,
                        "status": status,
                        "should_scale": False,
                        "finops_approved": False,
                        "reason": cost.get(
                            "reason",
                            "Remediation rejected by HA or cost policy.",
                        ),
                        "cost": cost,
                    }
                )
                continue

            plans.append(
                {
                    "service": service,
                    "status": status,
                    "should_scale": True,
                    "replica_delta": replica_delta,
                    "target_replicas": target_replicas,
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
                }
            )

        except Exception as exc:
            logger.exception(
                "Cost calculation failed for %s",
                service,
            )

            plans.append(
                {
                    "service": service,
                    "status": status,
                    "should_scale": False,
                    "error": str(exc),
                }
            )

    planning_prompt = f"""
You are an expert Kubernetes remediation planning agent.

Analyze the incident and the proposed remediation plans.

Incident ID:
{trace_id}

Incident analysis:
{state.get("incident_analysis", "")}

Root cause analysis:
{state.get("root_cause_analysis", "")}

Current service metrics:
{json.dumps(state.get("metrics", {}), indent=2, default=str)}

Calculated remediation plans:
{json.dumps(plans, indent=2, default=str)}

Provide:

1. Assessment of the proposed remediation.
2. Whether each proposed action addresses the observed issue.
3. Potential operational risks.
4. Possible side effects.
5. Recommendations for post-remediation verification.

Important rules:

- The supplied calculated plans are authoritative for target replicas.
- Do not change target replica counts.
- Do not invent infrastructure information.
- Do not override FinOps approval decisions.
- Do not bypass HA policies.
- Do not execute any action.
- Clearly identify any concerns with the proposed plan.

Return a technical remediation assessment.
"""

    planning_analysis = (
        "Remediation planning assessment unavailable."
    )

    try:
        response = await remediation_planner_llm.ainvoke(
            planning_prompt
        )

        planning_analysis = str(response.content)

    except Exception:
        logger.exception(
            "Remediation Planner LLM invocation failed"
        )

    audit.append(
        {
            "agent": "remediation_planner",
            "output": planning_analysis,
        }
    )

    approval_required = [
        plan
        for plan in plans
        if plan.get("should_scale")
        and not plan.get("finops_approved")
    ]

    if approval_required:
        FINOPS_BLOCKED_TOTAL.inc(
            len(approval_required)
        )

    return {
        "plans": plans,
        "approval_required": approval_required,
        "planning_analysis": planning_analysis,
        "audit": audit,
    }


