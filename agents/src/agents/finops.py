import json

from src.agents.base import BaseAgent
from src.llm import finops_llm


class FinOpsAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "finops",
            finops_llm,
        )

    async def assess(
        self,
        plans: list[dict],
        policy_limit: float,
    ) -> str:
        prompt = f"""
You are the FinOps Agent.

Review the following remediation plans:
{json.dumps(plans, indent=2, default=str)}

Automatic approval limit:
{policy_limit}

Explain:
1. Cost impact.
2. Plans requiring human approval.
3. Cost risks.
4. Cost optimization recommendations.

Rules:
- The supplied MCP cost calculations are authoritative.
- Do not modify calculated prices or target replicas.
- Do not approve actions.
- Do not override deterministic policy decisions.
"""
        try:
            return await self.invoke(prompt)
        except Exception:
            return "FinOps assessment unavailable."


