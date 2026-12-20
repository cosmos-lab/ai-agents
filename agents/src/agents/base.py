import json
import logging
from typing import Any


logger = logging.getLogger("cosmos-agents")


class BaseAgent:
    def __init__(self, name: str, llm):
        self.name = name
        self.llm = llm

    async def invoke(self, prompt: str) -> str:
        try:
            response = await self.llm.ainvoke(prompt)
            content = response.content

            if isinstance(content, str):
                return content

            return json.dumps(content, default=str)

        except Exception:
            logger.exception(
                "%s invocation failed",
                self.name,
            )
            raise


