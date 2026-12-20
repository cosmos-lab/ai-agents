import asyncio
import logging

from src.mcp_client import call_mcp_tool
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def verify_remediations(
    state: IncidentState,
) -> dict:
    trace_id = state["trace_id"]

    remediation_results = state.get(
        "remediation_results",
        [],
    )

    verification_results = []
    audit = []

    for item in remediation_results:
        if (
            item.get("action") != "SCALE"
            or item.get("status") != "SCALE_REQUESTED"
        ):
            continue

        service = item["service"]

        try:
            await asyncio.sleep(2)

            metrics = await call_mcp_tool(
                "get_service_metrics",
                {"service_name": service},
                trace_id,
            )

            if not isinstance(metrics, dict):
                metrics = {
                    "status": "UNKNOWN",
                    "raw_result": metrics,
                }

            status = str(
                metrics.get("status", "UNKNOWN")
            ).upper()

            verified = status == "HEALTHY"

            verification_results.append({
                "service": service,
                "verified": verified,
                "observed_status": status,
                "metrics": metrics,
                "details": (
                    "Service reports HEALTHY after remediation."
                    if verified
                    else (
                        "Service recovery is not verified. "
                        "Fresh metrics do not report HEALTHY."
                    )
                ),
            })

            audit.append({
                "agent": "verification",
                "tool": "get_service_metrics",
                "service": service,
                "output": metrics,
            })

        except Exception as exc:
            logger.exception(
                "Verification failed for %s",
                service,
            )

            verification_results.append({
                "service": service,
                "verified": False,
                "observed_status": "UNKNOWN",
                "details": str(exc),
            })

    updated_results = []

    verification_by_service = {
        item["service"]: item
        for item in verification_results
    }

    for result in remediation_results:
        updated = dict(result)

        verification = verification_by_service.get(
            result.get("service")
        )

        if verification:
            updated["verification"] = verification
            updated["status"] = (
                "VERIFIED"
                if verification["verified"]
                else "NOT_VERIFIED"
            )

        updated_results.append(updated)

    assessment = (
        f"Verified recoveries: "
        f"{sum(1 for item in verification_results if item['verified'])}. "
        f"Unverified recoveries: "
        f"{sum(1 for item in verification_results if not item['verified'])}."
    )

    return {
        "verification_results": verification_results,
        "verification_analysis": assessment,
        "results": updated_results,
        "audit": audit,
    }


