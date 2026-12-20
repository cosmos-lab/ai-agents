#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="cosmos-ai"
# Generate a unique tag per build (uses Git short hash if available, otherwise timestamp)
TAG=$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)
# Append timestamp even in git repos so uncommitted local edits still get a fresh tag
TAG="${TAG}-$(date +%H%M%S)"

echo "=== 0. Cleaning up old port-forwards ==="
pkill -f "kubectl port-forward -n ${NAMESPACE}" 2>/dev/null || true

echo "=== 1. Ensuring MicroK8s Addons & Namespace ==="
microk8s enable dns helm3 metrics-server observability hostpath-storage
microk8s kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | microk8s kubectl apply -f -

echo "=== 2. Building Images with Tag: ${TAG} ==="
podman build -t "localhost/cosmos-mcp:${TAG}" ./mcp-server
podman build -t "localhost/cosmos-orchestrator:${TAG}" ./agents

echo "=== 3. Importing Images into MicroK8s ==="
podman save "localhost/cosmos-mcp:${TAG}" | microk8s ctr image import -
podman save "localhost/cosmos-orchestrator:${TAG}" | microk8s ctr image import -

# Clean up local Podman image immediately after import to save disk space (keeps build cache!)
podman rmi "localhost/cosmos-mcp:${TAG}" "localhost/cosmos-orchestrator:${TAG}" >/dev/null 2>&1 || true

echo "=== 4. Deploying / Upgrading Helm Chart ==="
microk8s helm3 lint ./charts/cosmos-ai-agents

microk8s helm3 upgrade --install cosmos-release ./charts/cosmos-ai-agents \
  --namespace "${NAMESPACE}" \
  --set mcpServer.image.repository="localhost/cosmos-mcp" \
  --set mcpServer.image.tag="${TAG}" \
  --set mcpServer.image.pullPolicy="IfNotPresent" \
  --set agents.image.repository="localhost/cosmos-orchestrator" \
  --set agents.image.tag="${TAG}" \
  --set agents.image.pullPolicy="IfNotPresent" \
  --set mcpServer.executionMode="kubernetes" \
  --set demoWorkloads.enabled=true

echo "=== 5. Waiting for Rollouts ==="
# Ollama won't restart if its config didn't change, making subsequent runs fast
microk8s kubectl rollout status deployment/ollama -n "${NAMESPACE}" --timeout=300s
microk8s kubectl rollout status deployment/cosmos-mcp -n "${NAMESPACE}" --timeout=120s
microk8s kubectl rollout status deployment/cosmos-agents -n "${NAMESPACE}" --timeout=300s

echo "=== 5.1 Ensuring Ollama Model Exists ==="
MODEL="gemma3:1b"
if microk8s kubectl exec -n "${NAMESPACE}" deployment/ollama -- ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -qx "${MODEL}"; then
  echo "Model ${MODEL} already exists. Skipping pull."
else
  echo "Pulling missing model: ${MODEL}..."
  microk8s kubectl exec -n "${NAMESPACE}" deployment/ollama -- ollama pull "${MODEL}"
fi

echo "=== 6. Garbage Collecting Unused MicroK8s Images ==="
# Removes older tags from containerd while keeping currently running images
microk8s ctr images ls -q | grep -E "cosmos-(mcp|orchestrator):" | grep -v "${TAG}" | xargs -r microk8s ctr images rm 2>/dev/null || true

microk8s kubectl get pods -n "${NAMESPACE}"

echo "=== 7. Starting Port-Forwards ==="
nohup microk8s kubectl port-forward -n "${NAMESPACE}" svc/cosmos-mcp 8080:8080 >/tmp/pf-mcp.log 2>&1 &
nohup microk8s kubectl port-forward -n "${NAMESPACE}" svc/cosmos-agents 8090:8090 >/tmp/pf-agents.log 2>&1 &
sleep 2
echo "Deployment complete! Tag: ${TAG}"
