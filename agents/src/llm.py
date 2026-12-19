from langchain_ollama import ChatOllama

from src.config import (
    OLLAMA_HOST,
    INCIDENT_ANALYZER_MODEL,
    ROOT_CAUSE_MODEL,
    REMEDIATION_PLANNER_MODEL,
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


incident_analyzer_llm = create_llm(
    INCIDENT_ANALYZER_MODEL
)

root_cause_llm = create_llm(
    ROOT_CAUSE_MODEL
)

remediation_planner_llm = create_llm(
    REMEDIATION_PLANNER_MODEL
)

incident_summarizer_llm = create_llm(
    INCIDENT_SUMMARIZER_MODEL
)


