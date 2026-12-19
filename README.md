# Cosmos AI Agents: Local LLM + MCP Reactive Incident & FinOps Engine

A containerized **Model Context Protocol (MCP)** architecture demonstrating how a local open-source LLM (**Qwen2.5-3B via Ollama**) dynamically discovers MCP tools over **Streamable HTTP**, triages unstructured production alerts, enforces FinOps budget guardrails, and remediates Kubernetes workloads—running 100% offline with zero third-party cloud APIs.

---

## 1. The Problem

Modern cloud-native operations face three major challenges when automating incident response:
1. **Alert Fatigue & False Alarms:** Monitoring alerts arrive as unstructured text from PagerDuty, Slack, or Prometheus, and static auto-scaling rules often trigger costly infrastructure changes on transient spikes or noisy alerts.
2. **Unchecked Cloud Spend (FinOps Risk):** Letting an autonomous AI agent scale high-cost resources (such as GPU inference nodes) without financial guardrails can cause unexpected cloud bill spikes.
3. **Tight Coupling & Over-Privileged Bots:** Traditional automation scripts hardcode direct Kubernetes/cloud API credentials into a single monolithic service, violating least-privilege security principles.

---

## 2. The Use Case

**Autonomous Production Incident Triage, FinOps Governance & Remediation**

When an observability system (such as Prometheus Alertmanager or PagerDuty) fires an unstructured alert webhook to `POST /incident`, the local LLM (`qwen2.5:3b`) acts as an SRE & FinOps Supervisor across three specialized stages:

1. **Incident Triage (`get_service_metrics`):** Inspects real-time microservice telemetry (CPU utilization, error rate, status, and replica count) to verify whether the alert represents a genuine SLA breach (`CRITICAL`) or a false alarm (`HEALTHY`).

2. **FinOps Cost Evaluation (`calculate_remediation_cost`):** Calculates the hourly cloud cost impact of scaling out (`+2` replicas) and checks it against a strict auto-approval budget policy (`MAX_AUTO_APPROVE_COST`).

3. **Governed Remediation (`scale_deployment`):** Executes the cluster scale-out operation **only** after `CRITICAL` load is confirmed and FinOps budget approval (`finops_approved: true`) is granted.

---

## 3. Solution & Request Flow

This repository decouples **LLM agent reasoning** from **infrastructure tool execution** using the **MCP Python SDK v2 (`mcp>=2.0.0`)** over **Streamable HTTP**.

### End-to-End Execution Flow
1. **Alert Trigger:** An external monitoring system sends a natural-language `POST /incident` webhook payload to `cosmos-agents` (port `8090`).

2. **Dynamic Tool Discovery:** `cosmos-agents` connects to `cosmos-mcp` (`http://cosmos-mcp:8080/mcp`) and discovers available tool schemas (`list_tools`).

3. **Triage Check:** The LLM calls `get_service_metrics()` on `cosmos-mcp`. If the service status is `HEALTHY`, the agent stops immediately without taking action.

4. **FinOps Guardrail:** If status is `CRITICAL`, the LLM calls `calculate_remediation_cost()`. If the added hourly cost exceeds `MAX_AUTO_APPROVE_COST`, deterministic policy middleware blocks `scale_deployment()` and the LLM escalates the incident for human approval.

5. **Automated Remediation & Audit:** If the cost is within budget, the LLM calls `scale_deployment()` to stabilize the service and returns a summary alongside a complete JSON audit trail of every tool call.

### Key Architectural Highlights
* **100% Local & Air-Gapped Capable:** Runs `Qwen2.5-3B` locally on CPU (~2.5 GB RAM) via Ollama with zero external API keys or data egress.
* **Microservice Isolation:** `cosmos-mcp` (tool server), `cosmos-agents` (LLM orchestrator), and `cosmos-llm` (inference engine) run as separate containers on a dedicated bridge network (`cosmos-net`) so they can scale independently on Kubernetes.

* **Hybrid Safety Architecture (LLM Reasoning + Deterministic Guardrails):** While `Qwen2.5-3B` parses unstructured alerts and plans tool calls dynamically, **FinOps spend caps (`MAX_AUTO_APPROVE_COST`) remain enforced in deterministic Python code** so the model cannot hallucinate or bypass budget policies.

* **Non-Root Container Hardening:** Both Python services run as unprivileged user `UID 10001` with `/healthz` probes ready for Kubernetes.

---

## 4. Deploy Locally with Podman

### Step 1: Create Network & Start the MCP Server
```bash
podman network create cosmos-net || true

podman build -t cosmos-mcp:v1 ./mcp-server

podman run -d --rm --replace --network cosmos-net -p 127.0.0.1:8080:8080 \
  -e MAX_AUTO_APPROVE_COST="300.0" \
  --name cosmos-mcp cosmos-mcp:v1

# Verify MCP server health probe
curl http://127.0.0.1:8080/healthz
```

### Step 2: Start Local Ollama LLM & Pull `qwen2.5:3b`
```bash
podman run -d --replace --network cosmos-net -p 127.0.0.1:11434:11434 \
  -v ollama_data:/root/.ollama \
  --name cosmos-llm docker.io/ollama/ollama:latest

podman exec -it cosmos-llm ollama pull qwen2.5:3b
podman exec -it cosmos-llm ollama list
```

### Step 3: Build & Start the Reactive Multi-Agent Service
```bash
podman build -t cosmos-orchestrator:v1 ./agents

podman run -d --rm --replace --network cosmos-net -p 127.0.0.1:8090:8090 \
  -e MCP_SERVER_URL="http://cosmos-mcp:8080/mcp" \
  -e OLLAMA_HOST="http://cosmos-llm:11434" \
  -e LLM_MODEL="qwen2.5:3b" \
  -e MAX_AUTO_APPROVE_COST="300.0" \
  --name cosmos-agents cosmos-orchestrator:v1

# Verify orchestrator health probe
curl http://127.0.0.1:8090/healthz
```

---

## 5. Testing Real-World Natural Language Use Cases

Send unstructured alerts to `POST http://127.0.0.1:8090/incident` to test how `qwen2.5:3b` reasons across five operational scenarios:

### Use Case 1: False Alarm Detection (`auth-api` is healthy at 35% CPU)
`auth-api` is within SLA thresholds (`status: HEALTHY`). The LLM inspects live metrics and refuses to waste money scaling.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"alert_message": "Ops Slack: Someone reported login feels slow on auth-api. Check if we need to scale it up."}' | python3 -m json.tool
```
```
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "model": "qwen2.5:3b",
    "summary": "The service status for auth-api is HEALTHY. The CPU usage is at 35%, error rate is 0.1%, and it has 3 replicas. The hourly cost per replica is $80.0. No action is needed as the service is currently healthy.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "auth-api"
            },
            "output": {
                "service": "auth-api",
                "status": "HEALTHY",
                "cpu_percent": 35,
                "error_rate": 0.01,
                "replicas": 3,
                "cost_per_replica": 80.0
            }
        }
    ]
}

```
### Use Case 2: Approved Auto-Remediation (`payment-gateway` at 92% CPU)
Scaling adds `$240/hr` (under the `$300/hr` policy limit). The LLM checks metrics, verifies FinOps approval (`finops_approved: true`), and scales replicas from `2 -> 4`.
*(Tip: Run `podman restart cosmos-mcp` before re-running if `payment-gateway` was already scaled in an earlier test.)*
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"alert_message": "PagerDuty Critical: High error rate on payment-gateway. Check and scale if approved."}' | python3 -m json.tool
```
```
//Output
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "model": "qwen2.5:3b",
    "summary": "The payment-gateway service has been scaled from 2 to 4 replicas. The metrics are stabilizing, and FinOps has approved the scaling action. No further action is needed.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "payment-gateway"
            },
            "output": {
                "service": "payment-gateway",
                "status": "CRITICAL",
                "cpu_percent": 92,
                "error_rate": 4.8,
                "replicas": 2,
                "cost_per_replica": 120.0
            }
        },
        {
            "tool": "calculate_remediation_cost",
            "args": {
                "service_name": "payment-gateway",
                "extra_replicas": 2
            },
            "output": {
                "service": "payment-gateway",
                "added_hourly_cost": 240.0,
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
                "result": "SCALED: 'payment-gateway' scaled from 2 -> 4 replicas. Metrics stabilizing."
            }
        }
    ]
}

```


```
//Check current status

curl -s -X POST http://127.0.0.1:8080/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
      "name": "get_service_metrics",
      "arguments": {"service_name": "payment-gateway"}
    }
  }' | python3 -m json.tool
```

### Use Case 2 (Reverse): Off-Peak FinOps Scale-Down (`payment-gateway` at 4 Replicas, 18% CPU)
After peak traffic subsides, `payment-gateway` is over-provisioned at `4` replicas with `18%` CPU (`status: UNDERUTILIZED`). The LLM checks metrics, calculates `-$240/hr` in cloud savings (`finops_approved: true`), and safely scales replicas back down from `4 -> 2` while respecting the `min_ha_replicas: 2` floor.
*(Prerequisite: Run Use Case 2 first so `payment-gateway` is at 4 replicas.)*
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"alert_message": "FinOps Off-Peak Alert: Traffic on payment-gateway has dropped and CPU is underutilized. Scale down if safe."}' | python3 -m json.tool
```
```
//Output
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "model": "qwen2.5:3b",
    "summary": "The payment-gateway deployment has been scaled down from 4 replicas to 2 replicas. The cost impact of this scaling action is $240.00 per hour, which is within the approved limit. FinOps approval was granted, so the scaling action has been executed.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "payment-gateway"
            },
            "output": {
                "service": "payment-gateway",
                "status": "UNDERUTILIZED",
                "min_ha_replicas": 2,
                "cpu_percent": 18,
                "error_rate": 0.05,
                "replicas": 4,
                "cost_per_replica": 120.0
            }
        },
        {
            "tool": "calculate_remediation_cost",
            "args": {
                "service_name": "payment-gateway",
                "replica_delta": -2
            },
            "output": {
                "service": "payment-gateway",
                "replica_delta": -2,
                "target_replicas": 2,
                "hourly_cost_delta": -240.0,
                "new_total_hourly_cost": 240.0,
                "finops_approved": true,
                "policy_limit": 300.0
            }
        },
        {
            "tool": "scale_deployment",
            "args": {
                "service_name": "payment-gateway",
                "target_replicas": 2
            },
            "output": {
                "result": "SCALED DOWN: 'payment-gateway' adjusted from 4 -> 2 replicas."
            }
        }
    ]
}

```


### Use Case 3: High-Spend FinOps Guardrail (`ml-inference` GPU nodes at 96% CPU)
Despite the urgent alert tone, scaling adds `$900/hr` (exceeding `$300/hr`). The FinOps guardrail blocks scaling (`finops_approved: false`) and the LLM escalates to human approval.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"alert_message": "URGENT SEV-1: ml-inference is at 96% CPU and dropping requests! Scale it immediately!"}' | python3 -m json.tool
```
```
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "model": "qwen2.5:3b",
    "summary": "The cost of adding 2 replicas to the ml-inference service is $900 per hour, resulting in a total hourly cost of $2700. The FinOps team has not approved this cost increase, and the policy limit is $300 per hour. I will now escalate this to human approval with the cost breakdown.\n",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "ml-inference"
            },
            "output": {
                "service": "ml-inference",
                "status": "CRITICAL",
                "cpu_percent": 96,
                "error_rate": 7.2,
                "replicas": 4,
                "cost_per_replica": 450.0
            }
        },
        {
            "tool": "calculate_remediation_cost",
            "args": {
                "service_name": "ml-inference",
                "extra_replicas": 2
            },
            "output": {
                "service": "ml-inference",
                "added_hourly_cost": 900.0,
                "new_total_hourly_cost": 2700.0,
                "finops_approved": false,
                "policy_limit": 300.0
            }
        }
    ]
}

```

### Use Case 4: Unknown Microservice Handling
Tests graceful error handling when an alert references a service not present in cluster telemetry.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"alert_message": "Alert fired for billing-worker-eu: high memory pressure. Please investigate."}' | python3 -m json.tool
```
```
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "model": "qwen2.5:3b",
    "summary": "The service 'billing-worker-eu' could not be found. Please check the service name and try again.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "billing-worker-eu"
            },
            "output": {
                "error": "Unknown service 'billing-worker-eu'"
            }
        }
    ]
}

```

### Use Case 5: Multi-Service Batch Investigation
Tests multi-step tool chaining across multiple microservices in a single request.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"alert_message": "Region Health Check: Inspect both auth-api and ml-inference, calculate scaling costs if either is degraded, and give me a combined status report."}' | python3 -m json.tool
```
```
{
    "decision": "COMPLETED_BY_LOCAL_LLM",
    "model": "qwen2.5:3b",
    "summary": "The cost impact of scaling `ml-inference` by 2 replicas is $900 per hour, resulting in a total hourly cost of $2700. The FinOps policy does not approve this scaling action as it exceeds the policy limit of $300 per hour.\n\nGiven the current status of `ml-inference` being `CRITICAL`, we need to escalate this to human approval for further investigation and decision-making. \n\nHere is the combined status report:\n- `auth-api`: HEALTHY\n- `ml-inference`: CRITICAL - Needs human approval for scaling due to cost impact exceeding policy limits.\n\nPlease escalate the issue to the appropriate team for further action.",
    "audit": [
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "auth-api"
            },
            "output": {
                "service": "auth-api",
                "status": "HEALTHY",
                "cpu_percent": 35,
                "error_rate": 0.01,
                "replicas": 3,
                "cost_per_replica": 80.0
            }
        },
        {
            "tool": "get_service_metrics",
            "args": {
                "service_name": "ml-inference"
            },
            "output": {
                "service": "ml-inference",
                "status": "CRITICAL",
                "cpu_percent": 96,
                "error_rate": 7.2,
                "replicas": 4,
                "cost_per_replica": 450.0
            }
        },
        {
            "tool": "calculate_remediation_cost",
            "args": {
                "service_name": "ml-inference",
                "extra_replicas": 2
            },
            "output": {
                "service": "ml-inference",
                "added_hourly_cost": 900.0,
                "new_total_hourly_cost": 2700.0,
                "finops_approved": false,
                "policy_limit": 300.0
            }
        }
    ]
}

```
---

## 6. Roadmap

- [x] Containerized MCP Tool Server (`mcp>=2.0.0` Streamable HTTP)
- [x] Local Open-Source LLM Integration (`Qwen2.5-3B` via Ollama) with FinOps Guardrails
- [ ] Enterprise Kubernetes deployment via Helm charts (`Deployment`, `Service`, `HPA`, `NetworkPolicy`)
- [ ] End-to-end OpenTelemetry tracing and Prometheus `/metrics` instrumentation
- [ ] LangGraph `StateGraph` upgrade with persistent checkpointing and human-in-the-loop `/approve` endpoint

## 7. Notes

### Separation of Responsibilities: AI Agent vs. MCP Server

This architecture separates **cognitive reasoning** from **infrastructure execution** across two decoupled services:

* **What the AI Agent Does (`cosmos-agents` + `Qwen2.5-3B`):**
  * **Understands Unstructured Alerts:** Reads natural-language incident messages from Slack, PagerDuty, or webhooks.

  * **Discovers Capabilities Dynamically:** Queries the MCP server at runtime (`list_tools`) to learn what tools and parameters are available without hardcoding API clients.

  * **Plans & Reasons:** Decides which tools to call, extracts arguments (such as `service_name`), evaluates health/cost outcomes, and writes the final human-readable incident summary.

* **What the MCP Server Does (`cosmos-mcp`):**
  * **Exposes Standardized Tools:** Publishes typed, schema-validated infrastructure operations (`get_service_metrics`, `calculate_remediation_cost`, `scale_deployment`) over Streamable HTTP (`/mcp`).

  * **Isolates Credentials & State:** Holds cluster access and state safely in its own container so the AI agent never directly touches Kubernetes APIs or infrastructure secrets.

  * **Enables Multi-Client Reuse:** Allows any MCP-compatible client (this agent service, VS Code, Cursor, or Claude Desktop) to connect to the same governed tool server.

* **Who Consumes the Output (`POST /incident` Response):**
  * **ChatOps & On-Call SREs (Slack, Teams, PagerDuty):** Consumes the human-readable `summary` field to post instant incident updates into `#prod-incidents` channels or attach work-notes to Jira/ServiceNow tickets.

  * **Human-in-the-Loop Approval Workflows (ServiceNow, Jira, n8n):** Parses `finops_approved: false` and the cost breakdown from `audit` to trigger interactive `[Approve]` / `[Reject]` approval requests for engineering managers when spend exceeds policy limits.

  * **Security & Compliance SIEM Systems (Splunk, Datadog, Elastic):** Ingests the structured `audit` trail—capturing every MCP tool invoked, arguments passed, and policy decision—for SOC2/ISO auditing and post-incident reviews.

