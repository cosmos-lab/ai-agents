# AI-Driven Incident Remediation Platform
### Hybrid Multi-Agent Architecture with MCP and Human-in-the-Loop Governance

## 1. Overview

A production-aligned, containerized AI incident remediation reference architecture that automates Tier-1 incident triage and Kubernetes remediation using a local open-source LLM (**Gemma 3:1B via Ollama**).

The platform uses **LangGraph** for workflow orchestration and **Model Context Protocol (MCP)** for dynamically discovering and invoking infrastructure tools over stateless Streamable HTTP.

It combines LLM-based reasoning with deterministic FinOps, High-Availability, and policy guardrails to enable controlled infrastructure automation.

## 2. Architecture Components

| Component | Responsibility |
|---|---|
| FastAPI / Starlette API | Incident intake, approval endpoints, and status retrieval |
| Ollama + Gemma 3:1B | Local LLM inference |
| Incident Analyzer Agent | Analyzes incident context and service telemetry |
| Supervisor Agent | Coordinates incident analysis and remediation workflow |
| LangGraph | Stateful workflow orchestration and conditional routing |
| MCP Server | Exposes infrastructure capabilities as discoverable tools |
| FinOps Controls | Validates remediation cost and spending constraints |
| Policy Agent | Enforces safety and High-Availability policies |
| PostgreSQL Checkpointer | Persists workflow state and supports interruption/resumption |
| Kubernetes | Target infrastructure for remediation |

## 3. High-Level Workflow

```text
Incident API
     |
Incident Intake & State Initialization
     |
LangGraph Workflow
     |
Inspect Services
     |
MCP: Get Service Metrics
     |
Incident Analyzer Agent
     |
Supervisor Agent
     |
Calculate Remediation Plans
     |
MCP: Calculate Remediation Cost
     |
Check Actionable Plans
     |
Policy Validation
     |
Approval Required?
     |
     +---- Yes ----> Human Approval
     |                    |
     |              LangGraph Interrupt
     |                    |
     |              PostgreSQL Checkpoint
     |                    |
     |              Resume Workflow
     |
     +---- No -------------+
                           |
                   Execute Remediation
                           |
                   MCP: Scale Deployment
                           |
                   Verify Remediation
                           |
                   MCP: Get Service Metrics
                           |
                   Generate Incident Summary
                           |
                          END
```

## 4. Multi-Agent Design

The active workflow uses a hybrid approach:

- **Incident Analyzer Agent:** Interprets service metrics and incident context.
- **Supervisor Agent:** Coordinates the analysis and remediation process.
- **Policy Agent:** Performs policy validation within the workflow.

Additional agent implementations exist for root-cause analysis, FinOps, remediation, verification, and reporting, but are not currently invoked as independent agents in the active graph.

Planning, execution, verification, and reporting are primarily handled by deterministic workflow nodes.

## 5. MCP Integration

MCP provides a standardized interface between the AI orchestration layer and infrastructure operations.

Key tools include:

- `get_service_metrics`
- `calculate_remediation_cost`
- `scale_deployment`

The workflow discovers and invokes available MCP tools rather than embedding infrastructure operations directly inside the agents.

## 6. Safety and Governance

The platform follows a controlled automation model:

- Deterministic remediation planning.
- FinOps cost validation.
- Minimum replica and High-Availability constraints.
- Policy-based approval requirements.
- Human-in-the-loop approval using LangGraph interrupts.
- PostgreSQL-backed workflow checkpointing.
- Post-remediation health verification.

Infrastructure changes are executed only through validated remediation paths.

## 7. Technology Stack

| Layer | Technology |
|---|---|
| LLM | Gemma 3:1B |
| Local Inference | Ollama |
| Agent Orchestration | LangGraph |
| Tool Integration | MCP |
| MCP Transport | Stateless Streamable HTTP |
| API | FastAPI / Starlette |
| Workflow Persistence | PostgreSQL |
| Infrastructure | Kubernetes |
| Deployment | Docker / Containers |
| Language | Python |

## 8. Architectural Value

The architecture demonstrates:

- Hybrid multi-agent orchestration.
- Local LLM deployment and inference.
- MCP-based infrastructure tool integration.
- Stateful and resumable AI workflows.
- Deterministic AI safety and governance.
- Human-controlled infrastructure automation.
- Closed-loop remediation and verification.

**Design principle:** Use LLMs for contextual reasoning and coordination, deterministic code for policy enforcement and infrastructure execution, and human approval for sensitive operational decisions.
