import json
import os
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8080/mcp")
MAX_AUTO_APPROVE_HOURLY_COST = float(os.getenv("MAX_AUTO_APPROVE_COST", "300.0"))


class ReactiveAgent:
    """Agent scoped to specific MCP tools with reactive decision output."""

    def __init__(self, name: str, allowed_tools: set[str]):
        self.name = name
        self.allowed_tools = allowed_tools

    async def call_mcp(self, client: Client, tool_name: str, arguments: dict) -> dict | str:
        if tool_name not in self.allowed_tools:
            raise PermissionError(f"[{self.name}] denied access to '{tool_name}'")

        print(f"  -> [{self.name}] invoking '{tool_name}' ({arguments})")
        result = await client.call_tool(tool_name, arguments)
        if result.structured_content is not None:
            return result.structured_content
        raw = result.content[0].text if result.content else "{}"
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw


async def handle_incident(request: Request) -> JSONResponse:
    """Reactive webhook triggered when an alert fires (e.g., Prometheus Alertmanager)."""
    payload = await request.json()
    service_name = payload.get("service_name", "payment-gateway")
    alert_reason = payload.get("alert", "HighLatencyAlert")

    print(f"\n[ALERT RECEIVED] Service='{service_name}' | Alert='{alert_reason}'")
    audit_trail = []

    triage_agent = ReactiveAgent("TriageAgent", {"get_service_metrics"})
    finops_agent = ReactiveAgent("FinOpsAgent", {"calculate_remediation_cost"})
    remediation_agent = ReactiveAgent("RemediationAgent", {"scale_deployment"})

    async with Client(streamable_http_client(MCP_SERVER_URL)) as client:
        # Step 1: TriageAgent inspects live state
        metrics = await triage_agent.call_mcp(client, "get_service_metrics", {"service_name": service_name})
        audit_trail.append({"agent": "TriageAgent", "metrics": metrics})

        if "error" in metrics:
            return JSONResponse({"decision": "IGNORED", "reason": metrics["error"], "audit": audit_trail}, status_code=404)

        # Reactive Branch 1: False alarm check
        if metrics["cpu_percent"] < 80 and metrics["error_rate"] < 1.0:
            print(f"[DECISION] False alarm for '{service_name}'. No action needed.")
            return JSONResponse({
                "decision": "NO_ACTION_NEEDED",
                "reason": "Metrics within healthy SLA thresholds",
                "audit": audit_trail,
            })

        # Step 2: Critical load confirmed -> FinOpsAgent evaluates scale-out cost (+2 replicas)
        extra_replicas = 2
        cost_quote = await finops_agent.call_mcp(
            client,
            "calculate_remediation_cost",
            {"service_name": service_name, "extra_replicas": extra_replicas},
        )
        audit_trail.append({"agent": "FinOpsAgent", "quote": cost_quote})

        # Reactive Branch 2: FinOps Budget Guardrail
        if cost_quote["added_hourly_cost"] > MAX_AUTO_APPROVE_HOURLY_COST:
            print(f"[DECISION] Blocked! Cost +${cost_quote['added_hourly_cost']}/hr exceeds ${MAX_AUTO_APPROVE_HOURLY_COST}/hr limit.")
            return JSONResponse({
                "decision": "ESCALATED_TO_HUMAN",
                "reason": f"Scale-out adds ${cost_quote['added_hourly_cost']}/hr (exceeds auto-approve limit)",
                "audit": audit_trail,
            }, status_code=202)

        # Step 3: Within budget & critical -> RemediationAgent scales the deployment
        target_replicas = metrics["replicas"] + extra_replicas
        action_result = await remediation_agent.call_mcp(
            client,
            "scale_deployment",
            {"service_name": service_name, "target_replicas": target_replicas},
        )
        audit_trail.append({"agent": "RemediationAgent", "action": action_result})

        print(f"[DECISION] Auto-remediated '{service_name}' -> {target_replicas} replicas.")
        return JSONResponse({
            "decision": "AUTO_REMEDIATED",
            "action": action_result,
            "audit": audit_trail,
        })


async def healthz(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "cosmos-reactive-agents"})


app = Starlette(
    routes=[
        Route("/healthz", healthz, methods=["GET"]),
        Route("/incident", handle_incident, methods=["POST"]),
    ]
)


def main():
    uvicorn.run(app, host="0.0.0.0", port=8090)


if __name__ == "__main__":
    main()
