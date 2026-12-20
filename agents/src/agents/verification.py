import json

from src.agents.base import BaseAgent
from src.llm import verification_llm


class VerificationAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "verification_agent",
            verification_llm,
        )

    async def assess(
        self,
        remediation_results: list[dict],
        verification_results: list[dict],
    ) -> str:
        prompt = f"""
You are the Verification Agent.

Remediation execution results:
{json.dumps(remediation_results, indent=2, default=str)}

Fresh service metrics after remediation:
{json.dumps(verification_results, indent=2, default=str)}

Determine whether remediation appears successful.

Rules:
- Fresh metrics are the primary verification evidence.
- Do not claim success if metrics are unavailable.
- Distinguish accepted scaling requests from verified recovery.
- Identify services that remain unhealthy.
"""
        try:
            return await self.invoke(prompt)
        except Exception:
            return "Verification assessment unavailable."


