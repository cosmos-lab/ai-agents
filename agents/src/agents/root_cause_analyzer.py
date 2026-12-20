import json

from src.agents.base import BaseAgent
from src.llm import root_cause_llm


class RootCauseAnalyzerAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "root_cause_analyzer",
            root_cause_llm,
        )

    async def analyze(
        self,
        trace_id: str,
        services: list[str],
        metrics: dict,
    ) -> str:
        prompt = f"""
You are the Root Cause Analysis Agent.

Incident ID:
{trace_id}

Affected services:
{json.dumps(services)}

Observed service metrics:
{json.dumps(metrics, indent=2, default=str)}

Perform an evidence-based root cause analysis.

Return:
1. Most likely root cause.
2. Supporting evidence.
3. Alternative possible causes.
4. Confidence: LOW, MEDIUM, or HIGH.
5. Recommended investigation checks.
6. Potential impact if unresolved.

Rules:
- Do not invent Kubernetes events.
- Do not assume causation without evidence.
- Distinguish facts from hypotheses.
- Do not execute remediation.
"""
        return await self.invoke(prompt)


