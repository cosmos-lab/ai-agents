###__FILE_SEPARATOR__### ./agents/langgraph-flow.md

# LangGraph Incident Management Workflow

## 1. START

- 1.1 Receive incident webhook through `POST /incident`.
- 1.2 Validate webhook authentication.
- 1.3 Extract affected services from the payload.
- 1.4 Generate or retrieve `trace_id`.
- 1.5 Generate unique `thread_id`.
- 1.6 Initialize `IncidentState`.
- 1.7 Load LangGraph workflow with PostgreSQL checkpointing.

## 2. inspect_services

- 2.1 Iterate through the affected services.
- 2.2 Call MCP tool `get_service_metrics`.
- 2.3 Retrieve service health and metrics.
- 2.4 Store service metrics in `IncidentState`.
- 2.5 Record MCP requests and responses in audit logs.
- 2.6 Handle individual service metric lookup failures.

## 3. analyze_incident

- 3.1 Analyze incident metrics using Ollama (`qwen2.5:3b`).
- 3.2 Identify incident severity and unhealthy services.
- 3.3 Identify operational risks and observations.
- 3.4 Perform root cause analysis using Ollama (`deepseek-r1:7b`).
- 3.5 Identify probable root cause and supporting evidence.
- 3.6 Identify alternative causes and confidence level.
- 3.7 Store incident analysis and root cause analysis.
- 3.8 Record LLM outputs in audit logs.

## 4. calculate_plans

- 4.1 Evaluate the health status of each affected service.
- 4.2 Skip remediation for healthy services.
- 4.3 Mark services with metric lookup errors as unknown.
- 4.4 Calculate replica changes for supported remediation statuses.
  - CRITICAL: Increase replicas by 2.
  - UNDERUTILIZED: Decrease replicas by 2.
- 4.5 Call MCP tool `calculate_remediation_cost`.
- 4.6 Validate target replicas and remediation cost through the MCP response.
- 4.7 Apply HA and FinOps policy decisions returned by MCP.
- 4.8 Generate remediation plans.
- 4.9 Assess proposed remediation plans using Ollama (`qwen2.5:7b`).
- 4.10 Identify plans requiring human approval.
- 4.11 Store plans, planning analysis, and approval requirements.
- 4.12 Record planning activity in audit logs.

## 5. approval_gate

- 5.1 Check `approval_required` in `IncidentState`.
- 5.2 If no human approval is required:
  - Continue automatically.
  - Set `human_reviewed = false`.
  - Continue to `execute_remediations`.
- 5.3 If human approval is required:
  - Trigger LangGraph `interrupt()`.
  - Pause workflow execution.
  - Persist workflow state using PostgreSQL checkpointing.
  - Return `PENDING_HUMAN_APPROVAL`.
  - Wait for a human decision through `POST /approval/{thread_id}`.
- 5.4 Receive human approval or rejection.
- 5.5 Resume workflow using `Command(resume=...)`.
- 5.6 Store approval decision and reviewer information.
- 5.7 Continue to `execute_remediations`.

## 6. execute_remediations

- 6.1 Iterate through the generated remediation plans.
- 6.2 Skip services that do not require scaling.
- 6.3 Check automatic FinOps approval.
- 6.4 Check human approval for plans that require it.
- 6.5 Reject actions without the required approval.
- 6.6 Validate minimum HA replica requirements using `MIN_HA_REPLICAS`.
- 6.7 Call MCP tool `scale_deployment` for approved actions.
- 6.8 Execute Kubernetes deployment scaling.
- 6.9 Record scaling success or failure.
- 6.10 Record execution results and audit logs.

## 7. summarize_incident

- 7.1 Collect incident metrics and affected services.
- 7.2 Collect incident analysis and root cause analysis.
- 7.3 Collect remediation plans and planning analysis.
- 7.4 Collect remediation execution results.
- 7.5 Identify successful scaling actions.
- 7.6 Identify FinOps-rejected actions.
- 7.7 Identify failed or HA-blocked actions.
- 7.8 Generate the final incident report using Ollama (`llama3.1:8b`).
- 7.9 Use fallback summary if LLM summarization fails.
- 7.10 Store final summary and audit logs.

## 8. END

- 8.1 Complete LangGraph workflow.
- 8.2 Return incident summary.
- 8.3 Return remediation results.
- 8.4 Return audit logs.
- 8.5 Return incident completion response through `POST /incident` or the approval resume endpoint.

## 9. HUMAN APPROVAL API FLOW

- 9.1 Initial incident execution pauses at `approval_gate` when approval is required.
- 9.2 API returns HTTP 202 with:
  - `PENDING_HUMAN_APPROVAL`
  - `trace_id`
  - `thread_id`
  - `approval_required`
  - `approval_endpoint`
- 9.3 Human submits approval decision through `POST /approval/{thread_id}`.
- 9.4 Approval endpoint validates the request.
- 9.5 Retrieve saved LangGraph state using `thread_id`.
- 9.6 Resume workflow using `Command(resume=...)`.
- 9.7 If approved:
  - Execute eligible remediation actions.
  - Generate final incident summary.
- 9.8 If rejected:
  - Do not execute actions requiring human approval.
  - Continue processing other eligible plans.
  - Generate final incident summary.
- 9.9 Return final execution results and audit logs.

## 10. INCIDENT STATUS API

- 10.1 Retrieve workflow state through `GET /incidents/{thread_id}`.
- 10.2 Return incident status:
  - `PENDING_APPROVAL`
  - `COMPLETED`
- 10.3 Return affected services.
- 10.4 Return approval requirements.
- 10.5 Return remediation results.
- 10.6 Return incident summary.