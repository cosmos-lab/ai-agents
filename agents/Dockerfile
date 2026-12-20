FROM python:3.12-slim

RUN groupadd -g 10001 agentuser && \
    useradd -u 10001 -g agentuser -s /sbin/nologin -m agentuser

WORKDIR /app

COPY pyproject.toml .
COPY src/ ./src/

RUN pip install --no-cache-dir . && \
    chown -R 10001:10001 /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MCP_SERVER_URL="http://cosmos-mcp:8080/mcp" \
    OLLAMA_HOST="http://ollama.cosmos-ai.svc.cluster.local:11434" \
    LLM_MODEL="gemma3:1b" \
    SUPERVISOR_MODEL="gemma3:1b" \
    INCIDENT_ANALYZER_MODEL="gemma3:1b" \
    ROOT_CAUSE_MODEL="gemma3:1b" \
    FINOPS_MODEL="gemma3:1b" \
    POLICY_MODEL="gemma3:1b" \
    REMEDIATION_PLANNER_MODEL="gemma3:1b" \
    VERIFICATION_MODEL="gemma3:1b" \
    INCIDENT_SUMMARIZER_MODEL="gemma3:1b" \
    LLM_TEMPERATURE="0" \
    LLM_REQUEST_TIMEOUT="180" \
    MAX_AUTO_APPROVE_COST="300.0" \
    MIN_HA_REPLICAS="2"

USER 10001:10001

EXPOSE 8090

CMD ["python", "-m", "src.agent"]