import asyncio
import os
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8080/mcp")


class SpecialistAgent:
    """An autonomous agent scoped to a specific subset of MCP tools."""

    def __init__(self, name: str, allowed_tools: set[str]):
        self.name = name
        self.allowed_tools = allowed_tools

    async def run(self, client: Client, tool_name: str, arguments: dict) -> str:
        if tool_name not in self.allowed_tools:
            raise PermissionError(f"[{self.name}] blocked from calling '{tool_name}'")

        print(f"  -> [{self.name}] calling MCP tool '{tool_name}' with {arguments}...")
        result = await client.call_tool(tool_name, arguments)

        # Extract text content from v2 CallToolResult
        output = result.content[0].text if result.content else str(result.structured_content)
        print(f"  <- [{self.name}] received: {output}")
        return output


async def supervisor_workflow():
    print(f"Connecting Multi-Agent System to {MCP_SERVER_URL}...\n")

    # Pass the un-entered streamable_http_client context manager directly to Client()
    async with Client(streamable_http_client(MCP_SERVER_URL)) as client:
        # 1. Discover available tools from the MCP server
        tools_response = await client.list_tools()
        available = [t.name for t in tools_response.tools]
        print(f"[Supervisor] Discovered MCP tools: {available}\n")

        # 2. Initialize specialized agents with least-privilege tool scopes
        ops_agent = SpecialistAgent("OpsAgent", {"check_service_health"})
        finance_agent = SpecialistAgent("FinanceAgent", {"add_numbers", "calculate_budget"})

        # 3. Delegate tasks across agents
        print("[Supervisor] Step 1: Delegating health check to OpsAgent")
        health_report = await ops_agent.run(
            client, "check_service_health", {"service_name": "payment-gateway"}
        )

        print("\n[Supervisor] Step 2: Delegating cost estimation to FinanceAgent")
        cost_report = await finance_agent.run(
            client, "calculate_budget", {"base_cost": 1200.0, "tax_rate": 0.18}
        )

        # 4. Synthesize final multi-agent summary
        print("\n=== Final Supervisor Report ===")
        print(f"Infrastructure : {health_report}")
        print(f"Cluster Budget : {cost_report}")


def main():
    asyncio.run(supervisor_workflow())


if __name__ == "__main__":
    main()
