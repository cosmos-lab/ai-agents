from src.agents.base import BaseAgent
from src.llm import incident_summarizer_llm


class ReportingAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "reporting_agent",
            incident_summarizer_llm,
        )

    async def create_report(
        self,
        prompt: str,
    ) -> str:
        try:
            return await self.invoke(prompt)
        except Exception:
            return "Incident report generation unavailable."


