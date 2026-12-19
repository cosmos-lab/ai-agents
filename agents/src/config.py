import os


MCP_SERVER_URL = os.getenv(
    "MCP_SERVER_URL",
    "http://cosmos-mcp:8080/mcp",
)
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")

OLLAMA_HOST = os.getenv(
    "OLLAMA_HOST",
    "http://ollama.cosmos-ai.svc.cluster.local:11434",
)

LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:3b")

INCIDENT_ANALYZER_MODEL = os.getenv(
    "INCIDENT_ANALYZER_MODEL",
    "qwen2.5:3b",
)

ROOT_CAUSE_MODEL = os.getenv(
    "ROOT_CAUSE_MODEL",
    "deepseek-r1:7b",
)

REMEDIATION_PLANNER_MODEL = os.getenv(
    "REMEDIATION_PLANNER_MODEL",
    "qwen2.5:7b",
)

INCIDENT_SUMMARIZER_MODEL = os.getenv(
    "INCIDENT_SUMMARIZER_MODEL",
    "llama3.1:8b",
)

LLM_TEMPERATURE = float(
    os.getenv("LLM_TEMPERATURE", "0")
)

LLM_REQUEST_TIMEOUT = float(
    os.getenv("LLM_REQUEST_TIMEOUT", "180")
)

DATABASE_URL = os.getenv("DATABASE_URL", "")

MAX_AUTO_APPROVE_COST = float(
    os.getenv("MAX_AUTO_APPROVE_COST", "300.0")
)

MIN_HA_REPLICAS = int(
    os.getenv("MIN_HA_REPLICAS", "2")
)

POSTGRES_POOL_MAX_SIZE = int(
    os.getenv("POSTGRES_POOL_MAX_SIZE", "10")
)

AGENT_HOST = os.getenv("AGENT_HOST", "0.0.0.0")
AGENT_PORT = int(os.getenv("AGENT_PORT", "8090"))

KNOWN_SERVICES = [
    item.strip()
    for item in os.getenv(
        "KNOWN_SERVICES",
        "payment-gateway,auth-api,ml-inference,reporting-worker",
    ).split(",")
    if item.strip()
]


