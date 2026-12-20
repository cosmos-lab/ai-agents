import json

from src.agents.base import BaseAgent
from src.llm import supervisor_llm


class SupervisorAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "supervisor",
            supervisor_llm,
        )

    async def coordinate(
        self,
        incident_analysis: str,
        root_cause_analysis: str,
        services: list[str],
    ) -> dict:
        prompt = f"""
You are the Supervisor Agent coordinating specialist agents.

Affected services:
{json.dumps(services)}

Incident analysis:
{incident_analysis}

Root cause analysis:
{root_cause_analysis}

Determine whether the evidence supports a remediation investigation.

Return:
- assessment
- concerns
- recommended_next_step

Allowed next steps:
- PLAN_REMEDIATION
- INVESTIGATE
- NO_ACTION

Rules:
- You cannot authorize infrastructure changes.
- You cannot override deterministic policies.
- Do not invent evidence.
- If evidence is insufficient, prefer INVESTIGATE.
"""

        try:
            output = await self.invoke(prompt)

            next_step = "INVESTIGATE"
            normalized = output.upper()

            if "NO_ACTION" in normalized:
                next_step = "NO_ACTION"
            elif "PLAN_REMEDIATION" in normalized:
                next_step = "PLAN_REMEDIATION"

        except Exception:
            output = (
                "Supervisor LLM unavailable. "
                "Continue with deterministic planning and policy checks."
            )
            next_step = "PLAN_REMEDIATION"

        return {
            "assessment": output,
            "recommended_next_step": next_step,
        }
