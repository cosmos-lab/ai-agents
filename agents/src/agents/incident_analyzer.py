import json

from src.agents.base import BaseAgent
from src.llm import incident_analyzer_llm


class IncidentAnalyzerAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "incident_analyzer",
            incident_analyzer_llm,
        )

    async def analyze(
        self,
        trace_id: str,
        services: list[str],
        metrics: dict,
    ) -> str:
        prompt = f"""
You are the Incident Analyzer Agent in a production Kubernetes
incident response system.

Incident ID:
{trace_id}

Affected services:
{json.dumps(services)}

Observed metrics:
{json.dumps(metrics, indent=2, default=str)}

Analyze only the supplied evidence.

Return:
1. Severity: LOW, MEDIUM, HIGH, or CRITICAL.
2. Unhealthy services.
3. Confirmed observations.
4. Operational risks.
5. Recommended investigation steps.

Rules:
- Never invent metrics or Kubernetes events.
- Separate confirmed facts from hypotheses.
- Do not execute remediation.
- Do not override security, HA, or FinOps policies.
"""
        return await self.invoke(prompt)


