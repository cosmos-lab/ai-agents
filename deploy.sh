#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="cosmos-ai"

echo "=== 1. Enabling MicroK8s Addons ==="
microk8s enable dns helm3 metrics-server observability

echo "=== 2. Building Images with Podman & Importing into MicroK8s ==="
podman build -t localhost/cosmos-mcp:v1 ./mcp-server
podman build -t localhost/cosmos-orchestrator:v1 ./agents

podman save localhost/cosmos-mcp:v1 | microk8s ctr image import -
podman save localhost/cosmos-orchestrator:v1 | microk8s ctr image import -

echo "=== 3. Creating Namespace ==="
microk8s kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | microk8s kubectl apply -f -

echo "=== 4. Linting & Deploying Unified Helm Chart (Control Plane + Ollama + Demo Targets) ==="
microk8s helm3 lint ./charts/cosmos-ai-agents

microk8s helm3 upgrade --install cosmos-release ./charts/cosmos-ai-agents \
  --namespace "${NAMESPACE}" \
  --set mcpServer.image.repository="localhost/cosmos-mcp" \
  --set agents.image.repository="localhost/cosmos-orchestrator" \
  --set mcpServer.executionMode="kubernetes" \
  --set demoWorkloads.enabled=true

echo "=== 5. Waiting for Pods (Ollama downloads qwen2.5:3b on first boot) ==="
microk8s kubectl rollout status deployment/ollama -n "${NAMESPACE}" --timeout=300s
microk8s kubectl rollout status deployment/cosmos-mcp -n "${NAMESPACE}" --timeout=120s
microk8s kubectl rollout status deployment/cosmos-agents -n "${NAMESPACE}" --timeout=120s
microk8s kubectl get pods -n "${NAMESPACE}"
