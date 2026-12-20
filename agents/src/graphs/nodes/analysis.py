from src.agents.incident_analyzer import IncidentAnalyzerAgent
from src.state import IncidentState


incident_agent = IncidentAnalyzerAgent()


async def analyze_incident(
    state: IncidentState,
) -> dict:
    try:
        result = await incident_agent.analyze(
            state["trace_id"],
            state.get("services", []),
            state.get("metrics", {}),
        )
        outcome = "completed"
    except Exception as exc:
        result = f"Incident analysis failed: {exc}"
        outcome = "failed"

    return {
        "incident_analysis": result,
        "audit": [{
            "agent": "incident_analyzer",
            "step": 1,
            "output": result,
            "outcome": outcome,
        }],
    }


