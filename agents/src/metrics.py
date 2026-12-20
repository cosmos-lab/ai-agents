from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Histogram,
    generate_latest,
)


INCIDENTS_TOTAL = Counter(
    "cosmos_incidents_total",
    "Total incident webhooks processed",
    ["outcome"],
)

FINOPS_BLOCKED_TOTAL = Counter(
    "cosmos_finops_blocked_total",
    "Total scale actions requiring human FinOps approval",
)

HUMAN_APPROVALS_TOTAL = Counter(
    "cosmos_human_approvals_total",
    "Total human approval decisions",
    ["decision"],
)

INCIDENT_LATENCY = Histogram(
    "cosmos_incident_duration_seconds",
    "End-to-end incident processing latency",
)

AGENT_EXECUTIONS_TOTAL = Counter(
    "cosmos_agent_executions_total",
    "Total agent executions",
    ["agent", "outcome"],
)

AGENT_EXECUTION_LATENCY = Histogram(
    "cosmos_agent_execution_duration_seconds",
    "Agent execution duration",
    ["agent"],
)


def get_metrics():
    return generate_latest()


def get_metrics_content_type():
    return CONTENT_TYPE_LATEST


