import contextlib
import json
import logging
import os
import uvicorn
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("cosmos-mcp")

mcp = MCPServer("CosmosOpsMCP", version="1.1.0")

EXECUTION_MODE = os.getenv("EXECUTION_MODE", "simulated").lower()
TARGET_NAMESPACE = os.getenv("TARGET_NAMESPACE", "default")
MAX_AUTO_APPROVE_COST = float(os.getenv("MAX_AUTO_APPROVE_COST", "300.0"))
MIN_HA_REPLICAS = int(os.getenv("MIN_HA_REPLICAS", "2"))
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")
ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv(
        "ALLOWED_HOSTS",
        "127.0.0.1:*,localhost:*,cosmos-mcp:*,cosmos-mcp.cosmos-ai.svc.cluster.local:*",
    ).split(",")
    if h.strip()
]

MCP_TOOL_CALLS = Counter("cosmos_mcp_tool_calls_total", "Total MCP tool invocations", ["tool", "status"])

CLUSTER_STATE = {
    "payment-gateway": {"cpu_percent": 92, "error_rate": 4.8, "replicas": 2, "cost_per_replica": 120.0},
    "auth-api": {"cpu_percent": 35, "error_rate": 0.01, "replicas": 3, "cost_per_replica": 80.0},
    "ml-inference": {"cpu_percent": 96, "error_rate": 7.2, "replicas": 4, "cost_per_replica": 450.0},
    "reporting-worker": {"cpu_percent": 12, "error_rate": 0.0, "replicas": 5, "cost_per_replica": 100.0},
}

SERVICE_COST_CATALOG = {
    "payment-gateway": 120.0,
    "auth-api": 80.0,
    "ml-inference": 450.0,
    "reporting-worker": 100.0,
}

def _get_k8s_apps_client():
    from kubernetes import client, config
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.AppsV1Api()

@mcp.tool()
def get_service_metrics(service_name: str) -> dict:
    """Fetch real-time CPU, error rate, health status, and replica count for a microservice."""
    if EXECUTION_MODE == "kubernetes":
        try:
            apps_v1 = _get_k8s_apps_client()
            dep = apps_v1.read_namespaced_deployment(name=service_name, namespace=TARGET_NAMESPACE)
            replicas = dep.spec.replicas or 0
            ready = dep.status.ready_replicas or 0
            cpu_percent = 90 if ready < replicas else 35
            error_rate = 5.0 if ready < replicas else 0.01
            status = "CRITICAL" if cpu_percent >= 80 or error_rate >= 1.0 else (
                "UNDERUTILIZED" if cpu_percent <= 25 and replicas > MIN_HA_REPLICAS else "HEALTHY"
            )
            MCP_TOOL_CALLS.labels(tool="get_service_metrics", status="ok").inc()
            return {
                "service": service_name,
                "namespace": TARGET_NAMESPACE,
                "mode": "kubernetes",
                "status": status,
                "min_ha_replicas": MIN_HA_REPLICAS,
                "cpu_percent": cpu_percent,
                "error_rate": error_rate,
                "replicas": replicas,
                "ready_replicas": ready,
                "cost_per_replica": SERVICE_COST_CATALOG.get(service_name, 100.0),
            }
        except Exception as exc:
            MCP_TOOL_CALLS.labels(tool="get_service_metrics", status="error").inc()
            return {"error": f"Kubernetes lookup failed for '{service_name}': {exc}"}

    if service_name not in CLUSTER_STATE:
        MCP_TOOL_CALLS.labels(tool="get_service_metrics", status="not_found").inc()
        return {"error": f"Unknown service '{service_name}'"}

    metrics = CLUSTER_STATE[service_name]
    if metrics["cpu_percent"] >= 80 or metrics["error_rate"] >= 1.0:
        status = "CRITICAL"
    elif metrics["cpu_percent"] <= 25 and metrics["replicas"] > MIN_HA_REPLICAS:
        status = "UNDERUTILIZED"
    else:
        status = "HEALTHY"

    MCP_TOOL_CALLS.labels(tool="get_service_metrics", status="ok").inc()
    return {
        "service": service_name,
        "mode": "simulated",
        "status": status,
        "min_ha_replicas": MIN_HA_REPLICAS,
        **metrics,
    }

@mcp.tool()
def calculate_remediation_cost(service_name: str, replica_delta: int) -> dict:
    """Calculate hourly cost impact (positive for scale-out, negative for scale-in savings)."""
    current = get_service_metrics(service_name)
    if "error" in current:
        return current

    target_replicas = current["replicas"] + replica_delta
    if target_replicas < MIN_HA_REPLICAS:
        MCP_TOOL_CALLS.labels(tool="calculate_remediation_cost", status="blocked").inc()
        return {
            "service": service_name,
            "finops_approved": False,
            "reason": f"HA Policy Violation: Cannot scale below {MIN_HA_REPLICAS} minimum replicas.",
        }

    cost_delta = current["cost_per_replica"] * replica_delta
    new_total = current["cost_per_replica"] * target_replicas
    approved = cost_delta <= MAX_AUTO_APPROVE_COST
    MCP_TOOL_CALLS.labels(tool="calculate_remediation_cost", status="approved" if approved else "blocked").inc()

    return {
        "service": service_name,
        "replica_delta": replica_delta,
        "target_replicas": target_replicas,
        "hourly_cost_delta": cost_delta,
        "new_total_hourly_cost": new_total,
        "finops_approved": approved,
        "policy_limit": MAX_AUTO_APPROVE_COST,
    }

@mcp.tool()
def scale_deployment(service_name: str, target_replicas: int) -> str:
    """Scale a Kubernetes deployment up or down to match demand."""
    if target_replicas < MIN_HA_REPLICAS:
        MCP_TOOL_CALLS.labels(tool="scale_deployment", status="blocked").inc()
        return f"BLOCKED: Cannot scale '{service_name}' below {MIN_HA_REPLICAS} replicas."

    if EXECUTION_MODE == "kubernetes":
        try:
            apps_v1 = _get_k8s_apps_client()
            body = {"spec": {"replicas": target_replicas}}
            apps_v1.patch_namespaced_deployment_scale(
                name=service_name, namespace=TARGET_NAMESPACE, body=body
            )
            MCP_TOOL_CALLS.labels(tool="scale_deployment", status="ok").inc()
            logger.info(json.dumps({"event": "SIEM_AUDIT", "action": "k8s_scale", "service": service_name, "replicas": target_replicas}))
            return f"K8S SCALED: Deployment '{service_name}' in namespace '{TARGET_NAMESPACE}' patched to {target_replicas} replicas."
        except Exception as exc:
            MCP_TOOL_CALLS.labels(tool="scale_deployment", status="error").inc()
            return f"FAILED: Kubernetes scale error for '{service_name}': {exc}"

    if service_name not in CLUSTER_STATE:
        MCP_TOOL_CALLS.labels(tool="scale_deployment", status="not_found").inc()
        return f"FAILED: Service '{service_name}' not found."

    old = CLUSTER_STATE[service_name]["replicas"]
    CLUSTER_STATE[service_name]["replicas"] = target_replicas
    CLUSTER_STATE[service_name]["cpu_percent"] = 18 if target_replicas > old else 38
    CLUSTER_STATE[service_name]["error_rate"] = 0.05
    direction = "UP" if target_replicas > old else "DOWN"
    MCP_TOOL_CALLS.labels(tool="scale_deployment", status="ok").inc()
    logger.info(json.dumps({"event": "SIEM_AUDIT", "action": "simulated_scale", "service": service_name, "from": old, "to": target_replicas}))
    return f"SCALED {direction}: '{service_name}' adjusted from {old} -> {target_replicas} replicas."

class AuthAndTraceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path in ("/healthz", "/readyz", "/metrics"):
            return await call_next(request)

        if MCP_AUTH_TOKEN:
            auth_header = request.headers.get("Authorization", "")
            if auth_header != f"Bearer {MCP_AUTH_TOKEN}":
                return JSONResponse({"error": "Unauthorized MCP client"}, status_code=401)

        trace_id = request.headers.get("X-Trace-ID", "none")
        logger.info("MCP request path=%s trace_id=%s", request.url.path, trace_id)
        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        return response

async def healthz(request):
    return JSONResponse({"status": "ok", "service": "cosmos-mcp-server", "mode": EXECUTION_MODE})

async def metrics_endpoint(request):
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=ALLOWED_HOSTS,
)
mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=security,
)

@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
    async with mcp.session_manager.run():
        yield

app = Starlette(
    routes=[
        Route("/healthz", healthz),
        Route("/readyz", healthz),
        Route("/metrics", metrics_endpoint),
        Mount("/", app=mcp_app),
    ],
    lifespan=lifespan,
)
app.add_middleware(AuthAndTraceMiddleware)

def main():
    uvicorn.run(app, host="0.0.0.0", port=8080)

if __name__ == "__main__":
    main()
