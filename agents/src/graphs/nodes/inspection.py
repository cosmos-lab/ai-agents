import logging

from src.mcp_client import call_mcp_tool
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def inspect_services(
    state: IncidentState,
) -> dict:
    trace_id = state["trace_id"]
    metrics = {}
    audit = []

    for service in state.get("services", []):
        try:
            result = await call_mcp_tool(
                "get_service_metrics",
                {"service_name": service},
                trace_id,
            )

            if not isinstance(result, dict):
                result = {
                    "raw_result": result,
                    "status": "UNKNOWN",
                }

            metrics[service] = result

            audit.append({
                "agent": "inspection_agent",
                "tool": "get_service_metrics",
                "args": {"service_name": service},
                "output": result,
            })

        except Exception as exc:
            logger.exception(
                "Metrics lookup failed for %s",
                service,
            )

            metrics[service] = {
                "service": service,
                "status": "UNKNOWN",
                "error": str(exc),
            }

            audit.append({
                "agent": "inspection_agent",
                "service": service,
                "error": str(exc),
            })

    return {
        "metrics": metrics,
        "audit": audit,
    }


