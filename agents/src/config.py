import os


def env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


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

LLM_MODEL = os.getenv("LLM_MODEL", "gemma3:1b")

SUPERVISOR_MODEL = os.getenv(
    "SUPERVISOR_MODEL",
    LLM_MODEL,
)

INCIDENT_ANALYZER_MODEL = os.getenv(
    "INCIDENT_ANALYZER_MODEL",
    "gemma3:1b",
)

ROOT_CAUSE_MODEL = os.getenv(
    "ROOT_CAUSE_MODEL",
    "gemma3:1b",
)

FINOPS_MODEL = os.getenv(
    "FINOPS_MODEL",
    "gemma3:1b",
)

REMEDIATION_PLANNER_MODEL = os.getenv(
    "REMEDIATION_PLANNER_MODEL",
    "gemma3:1b",
)

VERIFICATION_MODEL = os.getenv(
    "VERIFICATION_MODEL",
    "gemma3:1b",
)

INCIDENT_SUMMARIZER_MODEL = os.getenv(
    "INCIDENT_SUMMARIZER_MODEL",
    "gemma3:1b",
)

LLM_TEMPERATURE = env_float("LLM_TEMPERATURE", 0)
LLM_REQUEST_TIMEOUT = env_float(
    "LLM_REQUEST_TIMEOUT",
    180,
)

DATABASE_URL = os.getenv("DATABASE_URL", "")

MAX_AUTO_APPROVE_COST = env_float(
    "MAX_AUTO_APPROVE_COST",
    300.0,
)

MIN_HA_REPLICAS = env_int("MIN_HA_REPLICAS", 2)

POSTGRES_POOL_MAX_SIZE = env_int(
    "POSTGRES_POOL_MAX_SIZE",
    10,
)

AGENT_HOST = os.getenv("AGENT_HOST", "0.0.0.0")
AGENT_PORT = env_int("AGENT_PORT", 8090)

MAX_INCIDENT_SERVICES = env_int(
    "MAX_INCIDENT_SERVICES",
    20,
)

MAX_WORKFLOW_RETRIES = env_int(
    "MAX_WORKFLOW_RETRIES",
    1,
)

KNOWN_SERVICES = [
    item.strip()
    for item in os.getenv(
        "KNOWN_SERVICES",
        "payment-gateway,auth-api,ml-inference,reporting-worker,payment-worker",
    ).split(",")
    if item.strip()
]


