import contextlib
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

mcp = MCPServer("CosmosMCPServer", version="0.1.0")

# --- Domain 1: Calculation & Finance Tools ---
@mcp.tool()
def add_numbers(a: int, b: int) -> int:
    """Add two numbers together."""
    return a + b

@mcp.tool()
def calculate_budget(base_cost: float, tax_rate: float = 0.18) -> dict:
    """Calculate total cost including tax."""
    tax = round(base_cost * tax_rate, 2)
    return {"base_cost": base_cost, "tax": tax, "total": round(base_cost + tax, 2)}

# --- Domain 2: Infrastructure & Ops Tools ---
@mcp.tool()
def check_service_health(service_name: str) -> str:
    """Check the operational status of a Kubernetes microservice."""
    healthy_services = {"auth-api", "payment-gateway", "cosmos-mcp"}
    if service_name in healthy_services:
        return f"HEALTHY: '{service_name}' is running with 99.99% SLA."
    return f"DEGRADED: '{service_name}' has elevated latency."

# --- Kubernetes Health & Readiness Probes ---
async def healthz(request):
    return JSONResponse({"status": "ok", "service": "cosmos-mcp-server"})

# Disable localhost-only host header blocking for container/K8s networking
security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=security,
)

# SDK v2 requires entering mcp.session_manager.run() in the host app lifespan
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
