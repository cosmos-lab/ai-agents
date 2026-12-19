import json
from typing import Any

import httpx
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from src.config import MCP_SERVER_URL, MCP_AUTH_TOKEN


def parse_tool_result(result: Any) -> Any:
    structured = getattr(result, "structured_content", None)

    if structured is not None:
        return structured

    content = getattr(result, "content", None) or []

    if content:
        raw = getattr(content[0], "text", None)

        if raw:
            try:
                return json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                return raw

    return {}


async def call_mcp_tool(
    tool_name: str,
    arguments: dict[str, Any],
    trace_id: str,
) -> Any:
    headers = {"X-Trace-ID": trace_id}

    if MCP_AUTH_TOKEN:
        headers["Authorization"] = f"Bearer {MCP_AUTH_TOKEN}"

    async with httpx.AsyncClient(
        headers=headers,
        timeout=30.0,
    ) as http_client:
        async with Client(
            streamable_http_client(
                MCP_SERVER_URL,
                http_client=http_client,
            )
        ) as mcp_client:
            result = await mcp_client.call_tool(
                tool_name,
                arguments,
            )

            if getattr(result, "isError", False):
                raise RuntimeError(
                    f"MCP tool {tool_name} returned an error"
                )

            return parse_tool_result(result)


