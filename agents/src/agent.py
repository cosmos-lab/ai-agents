import json
import logging
import os
import time
import uuid
import httpx
import uvicorn
from ollama import AsyncClient
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("cosmos-agents")

MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://cosmos-mcp:8080/mcp")
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://cosmos-llm:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:3b")
MAX_AUTO_APPROVE_COST = float(os.getenv("MAX_AUTO_APPROVE_COST", "300.0"))

INCIDENTS_TOTAL = Counter("cosmos_incidents_total", "Total incident webhooks processed", ["outcome"])
FINOPS_BLOCKED_TOTAL = Counter("cosmos_finops_blocked_total", "Total scale actions blocked by FinOps policy")
INCIDENT_LATENCY = Histogram("cosmos_incident_duration_seconds", "End-to-end incident processing latency")

ollama_client = AsyncClient(host=OLLAMA_HOST)

def mcp_tools_to_ollama_schema(mcp_tools) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in mcp_tools
    ]

async def handle_incident(request: Request) -> JSONResponse:
    if WEBHOOK_SECRET:
        if request.headers.get("Authorization") != f"Bearer {WEBHOOK_SECRET}":
            return JSONResponse({"error": "Invalid webhook credentials"}, status_code=401)

    trace_id = request.headers.get("X-Trace-ID") or str(uuid.uuid4())
    start_time = time.perf_counter()

    payload = await request.json()
    alert_text = payload.get("alert_message") or json.dumps(payload)
    logger.info("Incident received trace_id=%s alert=%s", trace_id, alert_text)

    audit_trail = []
    approved_services: set[str] = set()

    system_prompt = (
        "You are an SRE & FinOps Supervisor Agent. Follow these exact rules:\n"
        "1. Call get_service_metrics for the mentioned service.\n"
        "2. Check the 'status' field:\n"
        "   - If status is 'HEALTHY', stop and report no scaling is needed.\n"
        "   - If status is 'CRITICAL', call calculate_remediation_cost with replica_delta=2.\n"
        "   - If status is 'UNDERUTILIZED', call calculate_remediation_cost with replica_delta=-2 to save cloud cost.\n"
        "3. Look at 'finops_approved' in the cost result:\n"
        "   - If finops_approved is true, immediately call scale_deployment using the 'target_replicas' from the cost result.\n"
        "   - If finops_approved is false, DO NOT scale; explain why it was blocked."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Event received: {alert_text}"},
    ]

    headers = {"X-Trace-ID": trace_id}
    if MCP_AUTH_TOKEN:
        headers["Authorization"] = f"Bearer {MCP_AUTH_TOKEN}"

    http_client = httpx.AsyncClient(headers=headers, timeout=30.0)

    try:
        async with Client(streamable_http_client(MCP_SERVER_URL, http_client=http_client)) as mcp_client:
            tools_resp = await mcp_client.list_tools()
            ollama_tools = mcp_tools_to_ollama_schema(tools_resp.tools)

            for _ in range(6):
                response = await ollama_client.chat(
                    model=LLM_MODEL,
                    messages=messages,
                    tools=ollama_tools,
                    options={"temperature": 0.0},
                )
                msg = response.message
                messages.append(msg.model_dump(exclude_none=True))

                if not msg.tool_calls:
                    duration = round(time.perf_counter() - start_time, 3)
                    INCIDENT_LATENCY.observe(duration)
                    INCIDENTS_TOTAL.labels(outcome="completed").inc()

                    siem_record = {
                        "event": "SIEM_AUDIT",
                        "trace_id": trace_id,
                        "model": LLM_MODEL,
                        "duration_sec": duration,
                        "audit": audit_trail,
                    }
                    logger.info(json.dumps(siem_record))

                    return JSONResponse(
                        {
                            "decision": "COMPLETED_BY_LOCAL_LLM",
                            "trace_id": trace_id,
                            "model": LLM_MODEL,
                            "duration_sec": duration,
                            "summary": msg.content,
                            "audit": audit_trail,
                        },
                        headers={"X-Trace-ID": trace_id},
                    )

                for tool_call in msg.tool_calls:
                    fn_name = tool_call.function.name
                    fn_args = tool_call.function.arguments or {}

                    if fn_name == "scale_deployment" and fn_args.get("service_name") not in approved_services:
                        FINOPS_BLOCKED_TOTAL.inc()
                        tool_output = {
                            "blocked": True,
                            "reason": f"FinOps/HA Policy Violation: Scaling not approved (limit ${MAX_AUTO_APPROVE_COST}/hr).",
                        }
                    else:
                        mcp_res = await mcp_client.call_tool(fn_name, fn_args)
                        raw_out = (
                            mcp_res.structured_content
                            if mcp_res.structured_content is not None
                            else (mcp_res.content[0].text if mcp_res.content else "{}")
                        )
                        try:
                            tool_output = json.loads(raw_out) if isinstance(raw_out, str) else raw_out
                        except json.JSONDecodeError:
                            tool_output = raw_out

                        if fn_name == "calculate_remediation_cost" and isinstance(tool_output, dict):
                            if tool_output.get("finops_approved") is True:
                                approved_services.add(tool_output["service"])
                            else:
                                FINOPS_BLOCKED_TOTAL.inc()

                    audit_trail.append({"tool": fn_name, "args": fn_args, "output": tool_output})
                    messages.append({"role": "tool", "content": json.dumps(tool_output)})

        INCIDENTS_TOTAL.labels(outcome="max_steps").inc()
        return JSONResponse({"decision": "MAX_STEPS_REACHED", "trace_id": trace_id, "audit": audit_trail}, status_code=500)
    finally:
        await http_client.aclose()

async def healthz(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "model": LLM_MODEL})

async def metrics_endpoint(request: Request) -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

app = Starlette(
    routes=[
        Route("/healthz", healthz, methods=["GET"]),
        Route("/metrics", metrics_endpoint, methods=["GET"]),
        Route("/incident", handle_incident, methods=["POST"]),
    ]
)

def main():
    uvicorn.run(app, host="0.0.0.0", port=8090)

if __name__ == "__main__":
    main()
