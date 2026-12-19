import json
import logging
from typing import Any

from src.llm import (
    incident_analyzer_llm,
    root_cause_llm,
)
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def invoke_llm(
    llm,
    prompt: str,
    agent_name: str,
) -> str:
    try:
        response = await llm.ainvoke(prompt)

        content = response.content

        if isinstance(content, str):
            return content

        return json.dumps(content, default=str)

    except Exception:
        logger.exception(
            "%s LLM invocation failed",
            agent_name,
        )

        return (
            f"{agent_name} analysis unavailable. "
            "LLM invocation failed."
        )


async def analyze_incident(
    state: IncidentState,
) -> dict[str, Any]:
    metrics = state.get("metrics", {})

    services = state.get("services", [])

    metrics_json = json.dumps(
        metrics,
        indent=2,
        default=str,
    )

    incident_prompt = f"""
You are an experienced Kubernetes SRE incident analysis agent.

Your responsibility is to analyze production incidents.

Incident ID:
{state["trace_id"]}

Affected services:
{json.dumps(services)}

Service metrics:
{metrics_json}

Analyze the incident and provide:

1. Overall incident severity.
2. Which services are unhealthy.
3. Potential operational risks.
4. Immediate observations.
5. Recommended investigation steps.

Important rules:

- Use only the supplied metrics.
- Do not invent metrics or infrastructure events.
- Do not claim that an action has been executed.
- Distinguish confirmed observations from hypotheses.
- Do not recommend bypassing infrastructure policies.

Provide a clear technical analysis.
"""

    incident_analysis = await invoke_llm(
        incident_analyzer_llm,
        incident_prompt,
        "Incident Analyzer",
    )

    root_cause_prompt = f"""
You are a senior Kubernetes Site Reliability Engineer.

Perform root cause analysis for this incident.

Incident ID:
{state["trace_id"]}

Affected services:
{json.dumps(services)}

Service metrics:
{metrics_json}

Initial incident analysis:
{incident_analysis}

Provide:

1. Most likely root cause.
2. Supporting evidence.
3. Alternative possible causes.
4. Confidence level: LOW, MEDIUM, or HIGH.
5. Recommended investigation commands or checks.
6. Potential impact if the issue remains unresolved.

Important rules:

- Do not invent Kubernetes events.
- Do not assume a root cause without evidence.
- Clearly distinguish hypotheses from confirmed facts.
- Do not execute remediation actions.
- Do not bypass security, HA, or FinOps policies.

Provide a technical root cause analysis.
"""

    root_cause_analysis = await invoke_llm(
        root_cause_llm,
        root_cause_prompt,
        "Root Cause Analyzer",
    )

    audit = list(state.get("audit", []))

    audit.extend([
        {
            "agent": "incident_analyzer",
            "model": "incident_analyzer",
            "output": incident_analysis,
        },
        {
            "agent": "root_cause_analyzer",
            "model": "root_cause_analyzer",
            "output": root_cause_analysis,
        },
    ])

    return {
        "incident_analysis": incident_analysis,
        "root_cause_analysis": root_cause_analysis,
        "audit": audit,
    }


