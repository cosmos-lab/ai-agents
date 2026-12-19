#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Cosmos AI Agents - Production AWS EKS Deployment Script
# ==============================================================================
# Required Environment Variables:
#   AWS_ACCOUNT_ID    - 12-digit AWS account ID
#   AWS_REGION        - AWS region (e.g., ap-south-1, us-east-1)
#   TARGET_NAMESPACE  - Kubernetes namespace containing target workloads to manage
#
# Optional Environment Variables:
#   NAMESPACE         - Control-plane namespace (default: cosmos-ai)
#   OLLAMA_ENABLED    - Deploy in-cluster Ollama pod (default: false; set external OLLAMA_HOST)
#   OLLAMA_HOST       - External vLLM / Bedrock gateway / Ollama URL
#   LLM_MODEL         - Model name (default: qwen2.5:3b)
# ==============================================================================

: "${AWS_ACCOUNT_ID:?ERROR: Set AWS_ACCOUNT_ID (e.g., export AWS_ACCOUNT_ID=123456789012)}"
: "${AWS_REGION:?ERROR: Set AWS_REGION (e.g., export AWS_REGION=ap-south-1)}"
: "${TARGET_NAMESPACE:?ERROR: Set TARGET_NAMESPACE (e.g., export TARGET_NAMESPACE=prod-apps)}"

NAMESPACE="${NAMESPACE:-cosmos-ai}"
RELEASE_NAME="${RELEASE_NAME:-cosmos-release}"
OLLAMA_ENABLED="${OLLAMA_ENABLED:-false}"
OLLAMA_HOST="${OLLAMA_HOST:-http://ollama.${NAMESPACE}.svc.cluster.local:11434}"
LLM_MODEL="${LLM_MODEL:-qwen2.5:3b}"
IMAGE_TAG="${IMAGE_TAG:-$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)}"

ECR_REGISTRY="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
MCP_REPO="${ECR_REGISTRY}/cosmos-mcp"
AGENTS_REPO="${ECR_REGISTRY}/cosmos-orchestrator"

echo "=== 1. Pre-Flight Checks ==="
for cmd in aws kubectl helm podman openssl; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "ERROR: '$cmd' is required but not installed."; exit 1; }
done
kubectl cluster-info >/dev/null 2>&1 || { echo "ERROR: kubectl is not connected to an active cluster."; exit 1; }

echo "=== 2. Ensuring Amazon ECR Repositories Exist ==="
for repo in cosmos-mcp cosmos-orchestrator; do
  aws ecr describe-repositories --repository-names "${repo}" --region "${AWS_REGION}" >/dev/null 2>&1 || \
    aws ecr create-repository --repository-name "${repo}" --image-scanning-configuration scanOnPush=true --region "${AWS_REGION}" >/dev/null
done

echo "=== 3. Authenticating Podman with Amazon ECR ==="
aws ecr get-login-password --region "${AWS_REGION}" | \
  podman login --username AWS --password-stdin "${ECR_REGISTRY}"

echo "=== 4. Building & Pushing Multi-Arch Production Images (Tag: ${IMAGE_TAG}) ==="
podman build --platform linux/amd64 -t "${MCP_REPO}:${IMAGE_TAG}" ./mcp-server
podman build --platform linux/amd64 -t "${AGENTS_REPO}:${IMAGE_TAG}" ./agents

podman push "${MCP_REPO}:${IMAGE_TAG}"
podman push "${AGENTS_REPO}:${IMAGE_TAG}"

echo "=== 5. Resolving Service Secrets (Preserving Existing Tokens on Upgrade) ==="
kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f -

if kubectl get secret cosmos-ai-secrets -n "${NAMESPACE}" >/dev/null 2>&1; then
  echo "Reusing existing secrets from cosmos-ai-secrets..."
  MCP_AUTH_TOKEN=$(kubectl get secret cosmos-ai-secrets -n "${NAMESPACE}" -o jsonpath='{.data.MCP_AUTH_TOKEN}' | base64 --decode)
  WEBHOOK_SECRET=$(kubectl get secret cosmos-ai-secrets -n "${NAMESPACE}" -o jsonpath='{.data.WEBHOOK_SECRET}' | base64 --decode)
else
  echo "Generating fresh 32-byte production tokens..."
  MCP_AUTH_TOKEN=$(openssl rand -hex 32)
  WEBHOOK_SECRET=$(openssl rand -hex 32)
fi

echo "=== 6. Linting & Deploying Helm Chart (--atomic rollback enabled) ==="
helm lint ./charts/cosmos-ai-agents

helm upgrade --install "${RELEASE_NAME}" ./charts/cosmos-ai-agents \
  --namespace "${NAMESPACE}" \
  --atomic \
  --timeout 5m \
  --set mcpServer.image.repository="${MCP_REPO}" \
  --set mcpServer.image.tag="${IMAGE_TAG}" \
  --set mcpServer.image.pullPolicy="Always" \
  --set mcpServer.executionMode="kubernetes" \
  --set mcpServer.targetNamespace="${TARGET_NAMESPACE}" \
  --set agents.image.repository="${AGENTS_REPO}" \
  --set agents.image.tag="${IMAGE_TAG}" \
  --set agents.image.pullPolicy="Always" \
  --set ollama.enabled="${OLLAMA_ENABLED}" \
  --set agents.ollamaHost="${OLLAMA_HOST}" \
  --set agents.llmModel="${LLM_MODEL}" \
  --set demoWorkloads.enabled=false \
  --set security.mcpAuthToken="${MCP_AUTH_TOKEN}" \
  --set security.webhookSecret="${WEBHOOK_SECRET}"

echo "=== 7. Verifying Production Rollout ==="
kubectl rollout status deployment/cosmos-mcp -n "${NAMESPACE}" --timeout=120s
kubectl rollout status deployment/cosmos-agents -n "${NAMESPACE}" --timeout=120s
kubectl get pods,svc,hpa,networkpolicy -n "${NAMESPACE}"

echo ""
echo "======================================================================"
echo " DEPLOYMENT COMPLETE (${RELEASE_NAME} @ ${IMAGE_TAG})"
echo " Webhook Secret (save to Alertmanager/PagerDuty): ${WEBHOOK_SECRET}"
echo "======================================================================"
