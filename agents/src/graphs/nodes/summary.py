from src.state import IncidentState


async def summarize_incident(
    state: IncidentState,
) -> dict:
    results = state.get("results") or state.get(
        "remediation_results",
        [],
    )

    verified = [
        item for item in results
        if item.get("status") == "VERIFIED"
    ]

    not_verified = [
        item for item in results
        if item.get("status") == "NOT_VERIFIED"
    ]

    failed = [
        item for item in results
        if item.get("status") in (
            "SCALE_FAILED",
            "HA_POLICY_BLOCKED",
            "POLICY_BLOCKED",
            "FINOPS_REJECTED",
        )
    ]

    trace_id = state.get("trace_id")
    services = state.get("services", [])

    lines = [
        f"Incident {trace_id} processed.",
        f"Affected services: {', '.join(services)}.",
        f"Verified recoveries: {len(verified)}.",
        f"Not verified: {len(not_verified)}.",
        f"Failed or rejected actions: {len(failed)}.",
    ]

    supervisor = state.get("supervisor_decision", {})
    if supervisor:
        lines.append(
            "Supervisor decision: "
            + str(
                supervisor.get(
                    "recommended_next_step",
                    "UNKNOWN",
                )
            )
        )
        lines.append(
            "Supervisor assessment: "
            + str(supervisor.get("assessment", ""))
        )

    analysis = state.get("incident_analysis", "")
    if analysis:
        lines.append("Incident analysis:")
        lines.append(str(analysis))

    lines.append("Remediation results:")
    for item in results:
        lines.append(
            f"- {item.get('service')}: "
            f"{item.get('status')} "
            f"({item.get('action', 'NO_ACTION')})"
        )

    summary = "\n".join(lines)

    return {
        "summary": summary,
        "results": results,
        "workflow_status": "COMPLETED",
        "audit": [{
            "agent": "reporting",
            "type": "deterministic_summary",
            "output": summary,
        }],
    }


