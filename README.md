# Cosmos AI Agents: Reactive Multi-Agent Incident & FinOps Engine

Containerized **Model Context Protocol (MCP)** architecture demonstrating how specialized autonomous agents react to live production alerts, enforce FinOps budget guardrails, and remediate infrastructure issues over Streamable HTTP.

---

## 1. The Problem

Modern cloud-native operations face three major challenges when automating incident response:
1. **Alert Fatigue & False Alarms:** Static auto-scaling rules often trigger costly infrastructure changes on transient spikes or noisy alerts.

2. **Unchecked Cloud Spend (FinOps Risk):** Automated remediation scripts that scale high-cost resources (such as GPU inference nodes) without financial guardrails can cause unexpected cloud bill spikes.

3. **Tight Coupling & Over-Privileged Bots:** Traditional automation scripts hardcode direct Kubernetes/cloud API credentials into a single monolithic service, violating least-privilege security principles.

---

## 2. The Use Case

**Automated Production Incident & FinOps Remediation**

When an observability system (e.g., Prometheus Alertmanager or PagerDuty) fires an alert webhook to the orchestrator, three specialized agents collaborate to evaluate and resolve the incident safely:

* **TriageAgent:** Inspects real-time microservice telemetry (CPU utilization, error rate, replica count) to verify whether the alert represents a genuine SLA breach or a false alarm.

* **FinOpsAgent:** Calculates the hourly infrastructure cost impact of scaling out and enforces a strict auto-approval budget policy (`MAX_AUTO_APPROVE_COST`).

* **RemediationAgent:** Executes the cluster scale-out operation **only** after `TriageAgent` confirms critical load and `FinOpsAgent` approves the spend.

---

## 3. The Solution & Request Flow

This repository decouples **agent orchestration** from **infrastructure tool execution** using the **MCP Python SDK v2 (`mcp>=2.0.0`)** over **Streamable HTTP**.

### End-to-End Execution Flow
1. **Alert Trigger:** An external monitoring system sends a `POST /incident` webhook payload to `cosmos-agents` (port `8090`).

2. **Triage Check:** `TriageAgent` connects to `cosmos-mcp` (`POST /mcp` on port `8080`) and calls `get_service_metrics()`. If CPU and error rates are healthy, the workflow stops immediately (`NO_ACTION_NEEDED`).

3. **FinOps Guardrail:** If critical load is detected, `FinOpsAgent` calls `calculate_remediation_cost()` on `cosmos-mcp`. If the added hourly cost exceeds `MAX_AUTO_APPROVE_COST`, execution halts and escalates (`ESCALATED_TO_HUMAN`).

4. **Automated Remediation:** If the cost is within budget, `RemediationAgent` calls `scale_deployment()` on `cosmos-mcp` to scale out replicas and stabilize the service (`AUTO_REMEDIATED`).

5. **Audit Response:** `cosmos-agents` returns the final decision along with a complete JSON audit trail of every tool call.

### Key Architectural Highlights
* **Microservice Isolation:** `cosmos-mcp` (tool server) and `cosmos-agents` (reactive orchestrator) run as separate non-root (`UID 10001`) containers so they can scale independently on Kubernetes.

* **Least-Privilege Tool Scoping:** Each agent is restricted to an explicit allowlist of MCP tools (`allowed_tools`), preventing cross-domain privilege escalation.

* **Full Decision Audit Trail:** Every webhook call returns a structured JSON audit log capturing each agent's telemetry inputs, cost quotes, and final action.

### Note on Decision Engine (Deterministic Rules vs. LLM)

In the current version of this repository, the agents use **deterministic rule-based logic** (explicit threshold checks in Python) rather than a live Large Language Model (LLM) to make routing and scaling decisions.

* **Why this is intentional:** Separating the **MCP transport, role-scoped tool isolation, and FinOps guardrails** from non-deterministic LLM inference lets you test container networking, protocol handshakes, and security boundaries locally with zero API key costs or latency.

* **What stays in code vs. what moves to AI:** Even when an LLM (such as OpenAI, Gemini, or local Ollama) is plugged in to parse unstructured alerts and choose tool arguments dynamically, the **FinOps budget caps (`MAX_AUTO_APPROVE_COST`) and MCP `allowed_tools` scopes remain enforced in deterministic code** as hard enterprise safety guardrails.




## 4. Deploy and Test


### Step 1: Create a Container Network & Start the MCP Server
```
podman network create cosmos-net || true

podman build -t cosmos-mcp:v1 ./mcp-server

podman run -d --rm --network cosmos-net -p 127.0.0.1:8080:8080 --name cosmos-mcp cosmos-mcp:v1
```

### Test health endpoint
```
curl http://127.0.0.1:8080/healthz
```

### Step 2: Build & Start the Reactive Multi-Agent Service

```
podman build -t cosmos-orchestrator:v1 ./agents

podman run -d --rm --network cosmos-net -p 127.0.0.1:8090:8090 \
  -e MCP_SERVER_URL="http://cosmos-mcp:8080/mcp" \
  --name cosmos-agents cosmos-orchestrator:v1
```
### Test health endpoint
```
curl http://127.0.0.1:8090/healthz
```

## 5. Testing the Reactive Scenarios

Send simulated alerts to `POST http://127.0.0.1:8090/incident` to observe all three decision branches:

### Scenario A: False Alarm (`NO_ACTION_NEEDED`)
`auth-api` is running at 35% CPU. `TriageAgent` halts the workflow without invoking scaling tools.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"service_name": "auth-api", "alert": "CPUWarning"}'

//Output
{"decision":"NO_ACTION_NEEDED","reason":"Metrics within healthy SLA thresholds","audit":[{"agent":"TriageAgent","metrics":{"service":"auth-api","cpu_percent":35,"error_rate":0.01,"replicas":3,"cost_per_replica":80.0}}]}
```

### Scenario B: Critical Load Within Budget (`AUTO_REMEDIATED`)
`payment-gateway` is at 92% CPU. Scaling adds `$240/hr` (under the `$300/hr` limit), so `RemediationAgent` scales replicas from `2 -> 4`.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"service_name": "payment-gateway", "alert": "HighErrorRate"}'

//Output
{"decision":"NO_ACTION_NEEDED","reason":"Metrics within healthy SLA thresholds","audit":[{"agent":"TriageAgent","metrics":{"service":"payment-gateway","cpu_percent":41,"error_rate":0.05,"replicas":4,"cost_per_replica":120.0}}]}
```

### Scenario C: High-Cost Resource Protection (`ESCALATED_TO_HUMAN`)
`ml-inference` GPU nodes are at 96% CPU, but scaling adds `$900/hr`. `FinOpsAgent` blocks automatic execution and escalates for human approval.
```bash
curl -s -X POST http://127.0.0.1:8090/incident \
  -H "Content-Type: application/json" \
  -d '{"service_name": "ml-inference", "alert": "GPUSaturation"}'

//Output
{"decision":"ESCALATED_TO_HUMAN","reason":"Scale-out adds $900.0/hr (exceeds auto-approve limit)","audit":[{"agent":"TriageAgent","metrics":{"service":"ml-inference","cpu_percent":96,"error_rate":7.2,"replicas":4,"cost_per_replica":450.0}},{"agent":"FinOpsAgent","quote":{"service":"ml-inference","added_hourly_cost":900.0,"new_total_hourly_cost":2700.0}}]}
```

## 6. Roadmap

- [x] Containerized MCP Server & Reactive Multi-Agent Orchestrator (MCP SDK v2)
- [ ] LLM-driven autonomous reasoning (OpenAI / Gemini / Ollama integration)
- [ ] Enterprise Kubernetes deployment via Helm charts (`Deployment`, `Service`, `HPA`, `NetworkPolicy`)
- [ ] End-to-end OpenTelemetry tracing and Prometheus `/metrics` instrumentation


---
## Note on Decision Engine (Deterministic Rules vs. LLM)

In the current version of this repository, the agents use **deterministic rule-based logic** (explicit threshold checks in Python) rather than a live Large Language Model (LLM) to make routing and scaling decisions.

* **Why this is intentional:** Separating the **MCP transport, role-scoped tool isolation, and FinOps guardrails** from non-deterministic LLM inference to test container networking, protocol handshakes, and security boundaries locally with zero API key costs or latency.

* **What stays in code vs. what moves to AI:** Even when an LLM (such as OpenAI, Gemini, or local Ollama) is plugged in to parse unstructured alerts and choose tool arguments dynamically, the **FinOps budget caps (`MAX_AUTO_APPROVE_COST`) and MCP `allowed_tools` scopes remain enforced in deterministic code** as hard enterprise safety guardrails.

---