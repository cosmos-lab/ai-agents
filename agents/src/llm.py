from langchain_ollama import ChatOllama

from src.config import (
    OLLAMA_HOST,
    SUPERVISOR_MODEL,
    INCIDENT_ANALYZER_MODEL,
    ROOT_CAUSE_MODEL,
    FINOPS_MODEL,
    REMEDIATION_PLANNER_MODEL,
    VERIFICATION_MODEL,
    INCIDENT_SUMMARIZER_MODEL,
    LLM_TEMPERATURE,
    LLM_REQUEST_TIMEOUT,
)


def create_llm(model: str) -> ChatOllama:
    return ChatOllama(
        model=model,
        base_url=OLLAMA_HOST,
        temperature=LLM_TEMPERATURE,
        validate_model_on_init=False,
        client_kwargs={
            "timeout": LLM_REQUEST_TIMEOUT,
        },
    )


supervisor_llm = create_llm(SUPERVISOR_MODEL)

incident_analyzer_llm = create_llm(
    INCIDENT_ANALYZER_MODEL
)

root_cause_llm = create_llm(ROOT_CAUSE_MODEL)

finops_llm = create_llm(FINOPS_MODEL)

remediation_planner_llm = create_llm(
    REMEDIATION_PLANNER_MODEL
)

verification_llm = create_llm(VERIFICATION_MODEL)

incident_summarizer_llm = create_llm(
    INCIDENT_SUMMARIZER_MODEL
)


