import logging
from typing import Any

from src.llm import incident_summarizer_llm
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def summarize_incident(
    state: IncidentState,
) -> dict[str, Any]:

    results = state.get("results", [])

    scaled = [
        item
        for item in results
        if item.get("status") == "SCALED"
    ]

    rejected = [
        item
        for item in results
        if item.get("status") == "FINOPS_REJECTED"
    ]

    failed = [
        item
        for item in results
        if item.get("status") in (
            "SCALE_FAILED",
            "HA_POLICY_BLOCKED",
        )
    ]

    incident_data = {
        "trace_id": state["trace_id"],
        "services": state.get("services", []),
        "metrics": state.get("metrics", {}),
        "incident_analysis": state.get(
            "incident_analysis",
            "",
        ),
        "root_cause_analysis": state.get(
            "root_cause_analysis",
            "",
        ),
        "planning_analysis": state.get(
            "planning_analysis",
            "",
        ),
        "plans": state.get("plans", []),
        "results": results,
        "scaled_count": len(scaled),
        "finops_rejected_count": len(rejected),
        "failed_or_blocked_count": len(failed),
    }

    prompt = f"""
You are a senior SRE incident reporting agent.

Generate a professional production incident report.

Incident information:
{incident_data}

Include:

1. Incident overview.
2. Affected services.
3. Observed symptoms.
4. Root cause analysis.
5. Remediation actions attempted.
6. Successful remediation actions.
7. Failed or rejected actions.
8. FinOps approval information.
9. Remaining risks.
10. Recommended follow-up actions.

Important rules:

- Report only actions present in the supplied results.
- Never claim a failed action succeeded.
- Do not invent infrastructure events.
- Clearly identify unconfirmed root causes.
- Distinguish automated and human-approved actions.
- Use concise technical language.

Generate a final incident report.
"""

    try:
        response = await incident_summarizer_llm.ainvoke(
            prompt
        )

        summary = str(response.content)

        if not summary.strip():
            raise ValueError("Empty LLM summary")

    except Exception:
        logger.exception(
            "Incident Summarizer LLM invocation failed"
        )

        summary = (
            f"Incident {state['trace_id']} processed. "
            f"Services inspected: "
            f"{len(state.get('services', []))}. "
            f"Scaled: {len(scaled)}. "
            f"FinOps rejected: {len(rejected)}. "
            f"Failed or blocked: {len(failed)}."
        )

    audit = list(state.get("audit", []))

    audit.append(
        {
            "agent": "incident_summarizer",
            "output": summary,
        }
    )

    return {
        "summary": summary,
        "audit": audit,
    }


