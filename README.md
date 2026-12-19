# Deploy & Test
```
podman build -t cosmos-agents:v1 .
podman run --rm -p 8080:8080 --name cosmos-agents-v1 cosmos-agents:v1

curl -X POST http://127.0.0.1:8080/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list"
  }'
```