from src.agents.base import BaseAgent
from src.llm import remediation_planner_llm


class RemediationAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "remediation_agent",
            remediation_planner_llm,
        )

    async def assess(
        self,
        incident_analysis: str,
        root_cause_analysis: str,
        plans: list[dict],
    ) -> str:
        import json

        prompt = f"""
You are the Remediation Planning Agent.

Incident analysis:
{incident_analysis}

Root cause analysis:
{root_cause_analysis}

Deterministic MCP remediation plans:
{json.dumps(plans, indent=2, default=str)}

Assess:
1. Whether the proposed action addresses the observed issue.
2. Potential operational risks.
3. Possible side effects.
4. Post-remediation verification requirements.

Rules:
- MCP-calculated replica targets are authoritative.
- Never change target replica counts.
- Never override FinOps approval.
- Never bypass HA policies.
- Do not execute actions.
"""
        try:
            return await self.invoke(prompt)
        except Exception:
            return "Remediation assessment unavailable."


