import contextlib
import uvicorn
from starlette.applications import Starlette
from starlette.routing import Mount
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

mcp = MCPServer("SimpleMCPServer", version="0.1.0")

@mcp.tool()
def add_numbers(a: int, b: int) -> int:
    """Add two numbers together."""
    return a + b

# Disable DNS rebinding host restrictions for container/Kubernetes networking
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
    routes=[Mount("/", app=mcp_app)],
    lifespan=lifespan,
)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
