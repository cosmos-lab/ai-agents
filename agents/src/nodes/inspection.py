import logging
from typing import Any

from src.mcp_client import call_mcp_tool
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def inspect_services(
    state: IncidentState,
) -> dict[str, Any]:
    trace_id = state["trace_id"]
    metrics: dict[str, dict[str, Any]] = {}
    audit = list(state.get("audit", []))

    for service in state["services"]:
        try:
            result = await call_mcp_tool(
                "get_service_metrics",
                {"service_name": service},
                trace_id,
            )

            metrics[service] = result

            audit.append(
                {
                    "tool": "get_service_metrics",
                    "args": {"service_name": service},
                    "output": result,
                }
            )

        except Exception as exc:
            logger.exception(
                "Metrics lookup failed for %s",
                service,
            )

            metrics[service] = {
                "error": str(exc),
                "service": service,
            }

    return {
        "metrics": metrics,
        "audit": audit,
    }


