import contextlib
import os
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

mcp = MCPServer("CosmosOpsMCP", version="0.3.0")
MAX_AUTO_APPROVE_COST = float(os.getenv("MAX_AUTO_APPROVE_COST", "300.0"))
MIN_HA_REPLICAS = 2

CLUSTER_STATE = {
    "payment-gateway": {"cpu_percent": 92, "error_rate": 4.8, "replicas": 2, "cost_per_replica": 120.0},
    "auth-api": {"cpu_percent": 35, "error_rate": 0.01, "replicas": 3, "cost_per_replica": 80.0},
    "ml-inference": {"cpu_percent": 96, "error_rate": 7.2, "replicas": 4, "cost_per_replica": 450.0},
    "reporting-worker": {"cpu_percent": 12, "error_rate": 0.0, "replicas": 5, "cost_per_replica": 100.0},
}

@mcp.tool()
def get_service_metrics(service_name: str) -> dict:
    """Fetch real-time CPU, error rate, health status, and replica count for a microservice."""
    if service_name not in CLUSTER_STATE:
        return {"error": f"Unknown service '{service_name}'"}
    metrics = CLUSTER_STATE[service_name]

    if metrics["cpu_percent"] >= 80 or metrics["error_rate"] >= 1.0:
        status = "CRITICAL"
    elif metrics["cpu_percent"] <= 25 and metrics["replicas"] > MIN_HA_REPLICAS:
        status = "UNDERUTILIZED"
    else:
        status = "HEALTHY"

    return {
        "service": service_name,
        "status": status,
        "min_ha_replicas": MIN_HA_REPLICAS,
        **metrics,
    }

@mcp.tool()
def calculate_remediation_cost(service_name: str, replica_delta: int) -> dict:
    """Calculate hourly cost impact (positive for scale-out, negative for scale-in savings)."""
    svc = CLUSTER_STATE.get(service_name)
    if not svc:
        return {"error": f"Unknown service '{service_name}'"}

    target_replicas = svc["replicas"] + replica_delta
    if target_replicas < MIN_HA_REPLICAS:
        return {
            "service": service_name,
            "finops_approved": False,
            "reason": f"HA Policy Violation: Cannot scale below {MIN_HA_REPLICAS} minimum replicas.",
        }

    cost_delta = svc["cost_per_replica"] * replica_delta
    new_total = svc["cost_per_replica"] * target_replicas
    approved = cost_delta <= MAX_AUTO_APPROVE_COST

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
    if service_name not in CLUSTER_STATE:
        return f"FAILED: Service '{service_name}' not found."
    if target_replicas < MIN_HA_REPLICAS:
        return f"BLOCKED: Cannot scale '{service_name}' below {MIN_HA_REPLICAS} replicas."

    old = CLUSTER_STATE[service_name]["replicas"]
    CLUSTER_STATE[service_name]["replicas"] = target_replicas
    CLUSTER_STATE[service_name]["cpu_percent"] = 18 if target_replicas > old else 38
    CLUSTER_STATE[service_name]["error_rate"] = 0.05
    direction = "UP" if target_replicas > old else "DOWN"
    return f"SCALED {direction}: '{service_name}' adjusted from {old} -> {target_replicas} replicas."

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
