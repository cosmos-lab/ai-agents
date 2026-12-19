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
    LLM_MODEL="qwen2.5:3b" \
    INCIDENT_ANALYZER_MODEL="qwen2.5:3b" \
    ROOT_CAUSE_MODEL="deepseek-r1:7b" \
    REMEDIATION_PLANNER_MODEL="qwen2.5:7b" \
    INCIDENT_SUMMARIZER_MODEL="llama3.1:8b" \
    LLM_TEMPERATURE="0" \
    LLM_REQUEST_TIMEOUT="180"

USER 10001:10001

EXPOSE 8090

CMD ["python", "-m", "src.agent"]