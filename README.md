
# Create shared Podman network
```
podman network create cosmos-net || true
```

# Build & start MCP Server
```
podman build -t cosmos-mcp:v1 ./mcp-server
podman run -d --rm --network cosmos-net -p 127.0.0.1:8080:8080 --name cosmos-mcp cosmos-mcp:v1
```

# Test health endpoint
```
curl http://127.0.0.1:8080/healthz
```

# Build & run Multi-Agent Orchestrator
```
podman build -t cosmos-orchestrator:v1 ./agents
podman run --rm --network cosmos-net \
  -e MCP_SERVER_URL="http://cosmos-mcp:8080/mcp" \
  cosmos-orchestrator:v1
```

# Misc
```
../llmcode/export_code.sh \
"./agents" \
"./mcp-server"\
"./tmp" \
"./tmp" \
"./tmp" \
"output.txt"
```