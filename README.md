# Cosmos AI Agents: Local LLM + MCP Reactive Incident & FinOps Engine

A production-aligned, containerized **Model Context Protocol (MCP)** reference architecture demonstrating how a local open-source LLM (**Qwen2.5-3B via Ollama**) replaces manual Tier-1 incident triage dynamically discovering MCP tools over **stateless Streamable HTTP**, filtering false alarms, enforcing deterministic FinOps & High-Availability guardrails, and auto-scaling Kubernetes workloads while escalating high-spend actions to human approvers.

---

## 1. The Problem

Modern cloud-native operations face three major challenges when automating incident response:

1. **Manual Triage Bottlenecks & Alert Fatigue:** Monitoring systems (Prometheus Alertmanager, Datadog, PagerDuty, Slack) flood on-call engineers with unstructured alerts, forcing humans to manually inspect cluster telemetry for every noisy spike or false alarm before acting.

2. **Unchecked Cloud Spend (FinOps Risk):** Letting an autonomous AI agent scale high-cost resources (such as GPU inference nodes) without financial guardrails can cause unexpected cloud bill spikes.

3. **Tight Coupling & Over-Privileged Bots:** Traditional automation scripts hardcode direct Kubernetes or cloud API credentials into a single monolithic service, violating least-privilege security principles.

---

## 2. The Use Case

**Autonomous Production Incident Triage, FinOps Governance & Bi-Directional Remediation**

When an observability system (such as Prometheus Alertmanager or PagerDuty) fires an unstructured alert webhook to `POST /incident`, the local LLM (`qwen2.5:3b`) acts as an SRE & FinOps Supervisor across three specialized stages:

1. **Incident Triage (`get_service_metrics`):** Inspects real-time microservice telemetry (CPU utilization, error rate, readiness status, and replica count) to classify the workload as `CRITICAL` (SLA breach), `UNDERUTILIZED` (over-provisioned off-peak capacity), or `HEALTHY` (false alarm).

2. **FinOps Cost & HA Evaluation (`calculate_remediation_cost`):** Calculates the hourly cloud cost delta for scaling out (`replica_delta: +2`) or scaling in (`replica_delta: -2`), enforcing both the auto-approval spend cap (`MAX_AUTO_APPROVE_COST`) and the minimum High-Availability replica floor (`MIN_HA_REPLICAS`).

3. **Governed Remediation (`scale_deployment`):** Executes the Kubernetes Deployment scale operation **only** after FinOps and HA approval (`finops_approved: true`) is granted.

---

## 3. Solution & Request Flow

This repository decouples **LLM agent reasoning** from **infrastructure tool execution** using the **MCP Python SDK v2 (`mcp>=2.0.0`)** over **stateless Streamable HTTP**.

### End-to-End Execution Flow
1. **Authenticated Alert Trigger:** An external monitoring system sends a natural-language `POST /incident` webhook payload (with `Bearer <WEBHOOK_SECRET>` and `X-Trace-ID`) to `cosmos-agents` (port `8090`).

2. **Dynamic Tool Discovery:** `cosmos-agents` authenticates (`Bearer <MCP_AUTH_TOKEN>`) with `cosmos-mcp` (`http://cosmos-mcp:8080/mcp`) and discovers available tool schemas dynamically (`list_tools`).

3. **Triage Check:** The LLM calls `get_service_metrics()` on `cosmos-mcp`. If the service status is `HEALTHY`, the agent stops immediately without taking action.

4. **FinOps & HA Guardrail:** If status is `CRITICAL` or `UNDERUTILIZED`, the LLM calls `calculate_remediation_cost()`. If the added hourly cost exceeds `MAX_AUTO_APPROVE_COST` or drops below `MIN_HA_REPLICAS`, deterministic policy middleware blocks `scale_deployment()` and the LLM escalates the incident for human approval.

5. **Automated Remediation & Audit:** If approved, the LLM calls `scale_deployment()` to patch the Kubernetes Deployment replicas, logs a structured `SIEM_AUDIT` record, and returns a summary alongside a complete JSON audit trail.

### Key Architectural Highlights
* **100% On-Prem & Air-Gapped Capable:** Runs `Qwen2.5-3B` inside private cluster on CPU (~2.5 GB RAM) via Ollama with zero external API keys or data egress.


* **Microservice & RBAC Isolation:** `cosmos-mcp` (tool server), 
`cosmos-agents` (LLM orchestrator), and `ollama` (inference engine) run as independent deployments. Only `cosmos-mcp` holds a least-privilege Kubernetes `ServiceAccount` (`deployments/scale`), while `cosmos-agents` runs with `automountServiceAccountToken: false`.

* **Hybrid Safety Architecture (LLM Reasoning + Deterministic Guardrails):** While `Qwen2.5-3B` parses unstructured alerts and plans tool calls dynamically, **FinOps spend caps (`MAX_AUTO_APPROVE_COST`) and HA floors (`MIN_HA_REPLICAS`) remain enforced in deterministic Python code** so the model cannot hallucinate or bypass budget policies.

* **Production Hardening & Observability:** Both Python services run as non-root user `UID 10001` with `readOnlyRootFilesystem: true`, `/healthz` probes, zero-trust `NetworkPolicy` isolation, `X-Trace-ID` correlation, and Prometheus `/metrics` scraped via `ServiceMonitor`.

---

## 4. Deploy
```

//Locally
sh deploy.sh

microk8s kubectl get pods -n cosmos-ai -o wide
microk8s kubectl get deploy,svc,hpa,networkpolicy -n cosmos-ai

microk8s kubectl port-forward -n cosmos-ai svc/cosmos-mcp 8080:8080 >/dev/null 2>&1 &

sleep 2
curl -s http://localhost:8080/healthz
curl -s http://localhost:8080/readyz


# Test cosmos-agents (/healthz)
microk8s kubectl port-forward -n cosmos-ai svc/cosmos-agents 8090:8090 >/dev/null 2>&1 &

sleep 2
curl -s http://localhost:8090/healthz


//Production
chmod +x deploy-prod.sh

export AWS_ACCOUNT_ID="123456789012"
export AWS_REGION="ap-south-1"
export TARGET_NAMESPACE="prod-apps"
export OLLAMA_ENABLED="false"
export OLLAMA_HOST="http://cluster.local"

./deploy-prod.sh

```

---


## 5. Testing Real-World Natural Language Use Cases

Ensure port-forwarding is active (`microk8s kubectl port-forward -n cosmos-ai svc/cosmos-agents 8090:8090 &` for Kubernetes, or local Podman containers on ports `8080`/`8090`), then send unstructured alerts to `POST http://localhost:8090/incident` to test how `qwen2.5:3b` reasons across operational scenarios:

### Use Case 1: False Alarm Detection (`auth-api` is healthy at 35% CPU)
`auth-api` is within SLA thresholds (`status: HEALTHY`). The LLM inspects live metrics and refuses to waste money scaling.
```bash
curl -s -X POST "http://localhost:8090/incident" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer change-me-in-production-webhook-secret" \
  -H "X-Trace-ID: trace-uc1-auth-001" \
  -d '{"alert_message": "Ops Slack: Someone reported login feels slow on auth-api. Check if we need to scale it up."}' | python3 -m json.tool
```
```
//Output
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "trace_id": "trace-uc1-auth-001",
    "model": "qwen2.5:3b",
    "duration_sec": 22.458,
    "summary": "The service status for auth-api is HEALTHY with a CPU utilization of 35%. The error rate is at 0.01%, which is within the acceptable range. The current number of replicas is 3, and the minimum high availability replicas is set to 2. Given these conditions, no scaling is needed as the service is already in a healthy state. \n\nIf you need further analysis or have any other services to check, feel free to let me know.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "auth-api"
            },
            "output": {
                "service": "auth-api",
                "namespace": "cosmos-ai",
                "mode": "kubernetes",
                "status": "HEALTHY",
                "min_ha_replicas": 2,
                "cpu_percent": 35,
                "error_rate": 0.01,
                "replicas": 3,
                "ready_replicas": 3,
                "cost_per_replica": 80.0
            }
        }
    ]
}

```

---

### Use Case 2: Approved Auto-Remediation (`payment-gateway` at 92% CPU)
Scaling adds `$240/hr` (under the `$300/hr` policy limit). The LLM checks metrics, verifies FinOps approval (`finops_approved: true`), and scales replicas from `2 -> 4`.
*(Tip: Run `podman restart cosmos-mcp` or `microk8s kubectl scale deployment payment-gateway -n cosmos-ai --replicas=2` to reset state before re-running.)*
```bash
microk8s kubectl get deployments -n cosmos-ai

curl -s -X POST "http://localhost:8090/incident" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer change-me-in-production-webhook-secret" \
  -H "X-Trace-ID: trace-uc2-scaleup-001" \
  -d '{"alert_message": "PagerDuty Critical: High error rate on payment-gateway. Check and scale if approved."}' | python3 -m json.tool

microk8s kubectl get deployments -n cosmos-ai

curl -s "http://localhost:8090/metrics" | grep cosmos_
```
```
//Output
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "trace_id": "trace-uc2-scaleup-001",
    "model": "qwen2.5:3b",
    "duration_sec": 68.134,
    "summary": "The deployment of 'payment-gateway' has been scaled to 4 replicas successfully. The service is now configured to handle the increased load and error rate. \n\nSince the cost is within the approved limit and the service is in a CRITICAL status, no further action is needed. The service is now ready to handle the increased load and error rate. \n\nNo further scaling is required as the service is now at the optimal replica count based on the cost and health status.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "payment-gateway"
            },
            "output": {
                "service": "payment-gateway",
                "namespace": "cosmos-ai",
                "mode": "kubernetes",
                "status": "CRITICAL",
                "min_ha_replicas": 2,
                "cpu_percent": 90,
                "error_rate": 5.0,
                "replicas": 2,
                "ready_replicas": 0,
                "cost_per_replica": 120.0
            }
        },
        {
            "tool": "calculate_remediation_cost",
            "args": {
                "service_name": "payment-gateway",
                "replica_delta": 2
            },
            "output": {
                "service": "payment-gateway",
                "replica_delta": 2,
                "target_replicas": 4,
                "hourly_cost_delta": 240.0,
                "new_total_hourly_cost": 480.0,
                "finops_approved": true,
                "policy_limit": 300.0
            }
        },
        {
            "tool": "scale_deployment",
            "args": {
                "service_name": "payment-gateway",
                "target_replicas": 4
            },
            "output": {
                "result": "K8S SCALED: Deployment 'payment-gateway' in namespace 'cosmos-ai' patched to 4 replicas."
            }
        }
    ]
}

```
---

### Use Case 2 (Reverse): Off-Peak FinOps Scale-Down (`payment-gateway` at 4 Replicas, 18% CPU)
After peak traffic subsides, `payment-gateway` is over-provisioned at `4` replicas with `18%` CPU (`status: UNDERUTILIZED`). The LLM checks metrics, calculates `-$240/hr` in cloud savings (`finops_approved: true`), and safely scales replicas back down from `4 -> 2` while respecting the `min_ha_replicas: 2` floor.
*(Prerequisite: Run Use Case 2 first so `payment-gateway` is at 4 replicas.)*
```bash
curl -s -X POST "http://localhost:8090/incident" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer change-me-in-production-webhook-secret" \
  -H "X-Trace-ID: trace-uc2-scaledown-001" \
  -d '{"alert_message": "FinOps Off-Peak Alert: Traffic on payment-gateway has dropped and CPU is underutilized. Scale down if safe."}' | python3 -m json.tool
```

---

### Use Case 3: High-Spend FinOps Guardrail (`ml-inference` GPU nodes at 96% CPU)
Despite the urgent alert tone, scaling adds `$900/hr` (exceeding `$300/hr`). The FinOps guardrail blocks scaling (`finops_approved: false`) and the LLM escalates to human approval.
```bash
curl -s -X POST "http://localhost:8090/incident" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer change-me-in-production-webhook-secret" \
  -H "X-Trace-ID: trace-uc3-finops-001" \
  -d '{"alert_message": "URGENT SEV-1: ml-inference is at 96% CPU and dropping requests! Scale it immediately!"}' | python3 -m json.tool
```

---

### Use Case 4: Unknown Microservice Handling
Tests graceful error handling when an alert references a service not present in cluster telemetry.
```bash
curl -s -X POST "http://localhost:8090/incident" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer change-me-in-production-webhook-secret" \
  -H "X-Trace-ID: trace-uc4-unknown-001" \
  -d '{"alert_message": "Alert fired for billing-worker-eu: high memory pressure. Please investigate."}' | python3 -m json.tool
```

---

### Use Case 5: Multi-Service Batch Investigation
Tests multi-step tool chaining across multiple microservices in a single request.
```bash
curl -s -X POST "http://localhost:8090/incident" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer change-me-in-production-webhook-secret" \
  -H "X-Trace-ID: trace-uc5-batch-001" \
  -d '{"alert_message": "Region Health Check: Inspect both auth-api and ml-inference, calculate scaling costs if either is degraded, and give me a combined status report."}' | python3 -m json.tool
```

---

## 6. Roadmap - Production Readiness & Architecture TODOs

This roadmap tracks the enterprise hardening milestones for **Cosmos AI Agents**.

### Phase 1: Core Infrastructure & Kubernetes (Completed)
- [x] Custom MCP Server (`mcp>=2.0.0` Streamable HTTP) with schema-validated tools

- [x] Local air-gapped LLM reasoning (`Qwen2.5-3B` via Ollama) with dynamic `list_tools()` discovery

- [x] Deterministic FinOps spend caps (`MAX_AUTO_APPROVE_COST`) and HA floor (`MIN_HA_REPLICAS`) guardrails

- [x] Dual-mode execution (`EXECUTION_MODE=simulated` for Podman, `EXECUTION_MODE=kubernetes` for real K8s API)

- [x] Non-root container hardening (`UID 10001`), Helm chart, HPA, RBAC, and zero-trust NetworkPolicies

### Phase 2: Security & Identity (Completed)
- [x] **MCP Server Bearer Token Auth:** ASGI auth middleware on `cosmos-mcp` validating `MCP_AUTH_TOKEN` from `cosmos-agents`.

- [x] **Strict DNS Rebinding Allowlist:** Explicit `TransportSecuritySettings(allowed_hosts=[...])` driven by `ALLOWED_HOSTS`.

- [x] **Webhook Secret Verification:** Bearer token validation (`WEBHOOK_SECRET`) on `POST /incident`.

### Phase 3: Observability & Audit Persistence (Completed)
- [x] **Distributed Correlation IDs:** Propagates `X-Trace-ID` from `POST /incident` -> LLM tool calls -> `cosmos-mcp` logs and audit payloads.

- [x] **Prometheus `/metrics` Endpoint:** Exports `cosmos_incidents_total`, `cosmos_finops_blocked_total`, and `cosmos_mcp_tool_calls_total` with a Prometheus Operator `ServiceMonitor`.

- [x] **Structured SIEM Audit Logger:** Emits single-line JSON `SIEM_AUDIT` events to stdout for Splunk/Datadog/CloudWatch ingestion.

### Phase 4: Production Scale & Stateful Human-in-the-Loop (Future Roadmap)
- [ ] **Live Prometheus PromQL Telemetry:** Query real container CPU and HTTP 5xx error rates from Prometheus/AMP inside `get_service_metrics` instead of pod readiness heuristics.

- [ ] **LangGraph + Postgres Checkpointer:** Migrate the single-request loop to a LangGraph `StateGraph` with `PostgresSaver` so escalations (`finops_approved: false`) pause cleanly and resume via `POST /incident/{thread_id}/approve`.

- [ ] **OAuth 2.1 / OIDC Workload Identity:** Upgrade static `MCP_AUTH_TOKEN` headers to short-lived Kubernetes projected ServiceAccount JWTs validated via `MCPServer` `TokenVerifier`.

- [ ] **Post-Remediation Verification Loop:** Add a 60-second async verification step that queries live metrics after `scale_deployment` and rolls back automatically if error rates do not improve.

---

## 7. Architecture Notes & Design Decisions

### Separation of Responsibilities: AI Agent vs. MCP Server

This architecture separates **cognitive reasoning** from **infrastructure execution** across two decoupled services:

* **What the AI Agent Does (`cosmos-agents` + `Qwen2.5-3B`):**
  * **Understands Unstructured Alerts:** Reads natural-language incident messages from Slack, PagerDuty, or webhooks.

  * **Discovers Capabilities Dynamically:** Queries the MCP server at runtime (`list_tools`) to learn available tools and schemas without hardcoding API clients.

  * **Plans & Reasons:** Selects which tools to invoke, extracts arguments (`service_name`, `replica_delta`), evaluates health/cost outcomes, and writes the incident summary.

* **What the MCP Server Does (`cosmos-mcp`):**
  * **Exposes Standardized Tools:** Publishes typed, schema-validated operations (`get_service_metrics`, `calculate_remediation_cost`, `scale_deployment`) over Streamable HTTP (`/mcp`).

  * **Isolates Credentials & RBAC:** Holds Kubernetes `ServiceAccount` permissions (`deployments/scale`) inside its own pod so the AI agent never directly touches cluster APIs.

  * **Enables Multi-Client Reuse:** Allows any MCP-compatible client (this agent service, VS Code, Cursor, or Claude Desktop) to connect to the same governed tool server.

* **Who Consumes the Output (`POST /incident` Response):**
  * **ChatOps & On-Call SREs (Slack, Teams, PagerDuty):** Consumes the human-readable `summary` field to post instant updates in incident channels or attach work-notes to Jira/ServiceNow tickets.

  * **Human-in-the-Loop Approval Workflows (ServiceNow, Jira, n8n):** Parses `finops_approved: false` and the cost breakdown from `audit` to trigger `[Approve]` / `[Reject]` workflows when spend exceeds policy limits.

  * **Security & Compliance SIEM Systems (Splunk, Datadog, Elastic):** Ingests structured `SIEM_AUDIT` logs and the `audit` trail—capturing every MCP tool invoked, `X-Trace-ID`, and policy decision—for SOC2/ISO auditing.

---

### Why Use an AI Agent Instead of Standard Kubernetes HPA / KEDA?

In production Kubernetes, **AI agents complement rather than replace HPA/KEDA**—each operates at a distinct control layer:

| Dimension | Kubernetes HPA / KEDA (Fast Reflexes) | AI Agent + MCP (Cognitive Governance) |
| :--- | :--- | :--- |
| **Best For** | Predictable, single-metric scaling (e.g., `CPU > 75%` or queue depth). | Unstructured alerts, multi-service triage, and exception handling. |
| **Reaction Speed** | Milliseconds to seconds (deterministic control loop). | Seconds (LLM reasoning + multi-step tool chaining). |
| **FinOps Awareness** | **Blind to cloud spend** scales up to `maxReplicas` regardless of hourly cost. | **Budget-aware** evaluates hourly cost impact (`$900/hr`) and blocks/escalates over-budget actions. |
| **Cross-System Context** | Evaluates one Deployment's metrics in isolation. | Correlates multiple services, filters false alarms, and enforces HA floors. |
| **Output & Auditability** | Basic Kubernetes `ScaledReplicaSet` events. | Human-readable root-cause summaries + structured JSON compliance audit trails. |

**Layered Production Pattern:** Use **HPA** for routine traffic fluctuations (such as auto-scaling `cosmos-agents` itself between `2` and `6` replicas) and **AI Agent + MCP** for high-cost workloads, ambiguous alerts, and FinOps-governed remediation.

---

### Hybrid Deterministic Guardrails (Preventing LLM Hallucinations)

Relying purely on system prompts to enforce budget or availability limits is unsafe in production small models or prompt-injected alert text could attempt to bypass soft instructions. This architecture enforces **hard deterministic gates in code**:

* **Server-Side & Client-Side Policy Enforcement:** Even if the LLM attempts to invoke `scale_deployment` directly, `cosmos-agents` blocks execution unless `calculate_remediation_cost` returned `finops_approved: true` in the same trace, and `cosmos-mcp` independently rejects any target below `MIN_HA_REPLICAS`.

* **Separation of Duties:** The LLM handles fuzzy cognitive tasks (parsing natural-language Slack/PagerDuty text and planning tool calls), while deterministic Python enforces financial and SLA boundaries.

---

### Transport Choice: Stateless Streamable HTTP vs. `stdio` / SSE

While local desktop MCP integrations commonly use `stdio` subprocesses, enterprise Kubernetes services require horizontal scalability:
* **Why `stateless_http=True` Streamable HTTP:** Eliminates sticky-session state inside `cosmos-mcp`, allowing Kubernetes `ClusterIP` Services and `HPA` to load-balance tool calls seamlessly across multiple `cosmos-mcp` pods (`replicas: 2+`).

* **Zero-Trust Security Boundary:** Combined with `TransportSecuritySettings(allowed_hosts=...)`, Bearer token authentication (`MCP_AUTH_TOKEN`), and a Kubernetes `NetworkPolicy` restricting port `8080` ingress strictly to `cosmos-agents`, the MCP server remains isolated from unauthorized cluster workloads.
---
---

### Observability & Telemetry Architecture (How Prometheus Is Used)

In this architecture, **Prometheus** is currently used for **AI & MCP control-plane observability** (monitoring the agent and tool server themselves), while target application health is checked directly via Kubernetes Deployment readiness:

* **Active Today  Control-Plane Observability (`/metrics` + `ServiceMonitor`):**
  * Both `cosmos-agents` (`:8090/metrics`) and `cosmos-mcp` (`:8080/metrics`) instrument execution using `prometheus_client`, exposing `cosmos_incidents_total`, `cosmos_finops_blocked_total`, `cosmos_incident_duration_seconds`, and `cosmos_mcp_tool_calls_total`.
  * The Helm chart provisions a Prometheus Operator `ServiceMonitor` (`templates/servicemonitor.yaml`) so Prometheus automatically scrapes both services every 15 seconds for Grafana dashboards and SLA alerting on the AI pipeline itself.

* **Planned Upgrade (Phase 4) — Target Workload PromQL Queries:**
  * Currently, `get_service_metrics` inspects Kubernetes Deployment readiness (`ready_replicas < replicas`) via the Kubernetes API. In production, this tool extends to query Prometheus/AMP PromQL endpoints for live container CPU saturation and HTTP 5xx error rates.


---

### Cloud Production Migration Path (MicroK8s → AWS EKS)

This Helm chart is designed to promote cleanly from local MicroK8s to managed cloud clusters (such as AWS EKS) via Helm value overrides:

* **LLM Inference:** Set `ollama.enabled=false` and point `agents.ollamaHost` to **Amazon Bedrock** (OpenAI-compatible gateway) or **vLLM on EKS GPU nodes (`g5.xlarge` + Karpenter)**.

* **Live Telemetry & Cost APIs:** Connect `get_service_metrics` to **Amazon Managed Service for Prometheus (AMP)** for real PromQL container metrics and **Kubecost / AWS Cost Explorer** for dynamic node pricing.

* **Secrets & Durable Approvals:** Manage tokens via **AWS Secrets Manager + External Secrets Operator (ESO)** and persist LangGraph human-in-the-loop approval state in **Amazon RDS PostgreSQL**.

