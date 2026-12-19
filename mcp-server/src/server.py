import contextlib
import os
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

mcp = MCPServer("CosmosOpsMCP", version="0.2.0")
MAX_AUTO_APPROVE_COST = float(os.getenv("MAX_AUTO_APPROVE_COST", "300.0"))

CLUSTER_STATE = {
    "payment-gateway": {"cpu_percent": 92, "error_rate": 4.8, "replicas": 2, "cost_per_replica": 120.0},
    "auth-api": {"cpu_percent": 35, "error_rate": 0.01, "replicas": 3, "cost_per_replica": 80.0},
    "ml-inference": {"cpu_percent": 96, "error_rate": 7.2, "replicas": 4, "cost_per_replica": 450.0},
}

@mcp.tool()
def get_service_metrics(service_name: str) -> dict:
    """Fetch real-time CPU, error rate, health status, and replica count for a microservice."""
    if service_name not in CLUSTER_STATE:
        return {"error": f"Unknown service '{service_name}'"}
    metrics = CLUSTER_STATE[service_name]
    is_critical = metrics["cpu_percent"] >= 80 or metrics["error_rate"] >= 1.0
    return {
        "service": service_name,
        "status": "CRITICAL" if is_critical else "HEALTHY",
        **metrics,
    }

@mcp.tool()
def calculate_remediation_cost(service_name: str, extra_replicas: int) -> dict:
    """Calculate the hourly FinOps cost impact and policy approval status of scaling a service."""
    svc = CLUSTER_STATE.get(service_name)
    if not svc:
        return {"error": f"Unknown service '{service_name}'"}
    added_cost = svc["cost_per_replica"] * extra_replicas
    new_total = svc["cost_per_replica"] * (svc["replicas"] + extra_replicas)
    approved = added_cost <= MAX_AUTO_APPROVE_COST
    return {
        "service": service_name,
        "added_hourly_cost": added_cost,
        "new_total_hourly_cost": new_total,
        "finops_approved": approved,
        "policy_limit": MAX_AUTO_APPROVE_COST,
    }

@mcp.tool()
def scale_deployment(service_name: str, target_replicas: int) -> str:
    """Execute a Kubernetes deployment scale-out to mitigate load."""
    if service_name not in CLUSTER_STATE:
        return f"FAILED: Service '{service_name}' not found."
    old = CLUSTER_STATE[service_name]["replicas"]
    CLUSTER_STATE[service_name]["replicas"] = target_replicas
    CLUSTER_STATE[service_name]["cpu_percent"] = 41
    CLUSTER_STATE[service_name]["error_rate"] = 0.05
    return f"SCALED: '{service_name}' scaled from {old} -> {target_replicas} replicas. Metrics stabilizing."

async def healthz(request):
    return JSONResponse({"status": "ok", "service": "cosmos-mcp-server"})

security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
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
        Mount("/", app=mcp_app),
    ],
    lifespan=lifespan,
)

def main():
    uvicorn.run(app, host="0.0.0.0", port=8080)

if __name__ == "__main__":
    main()
