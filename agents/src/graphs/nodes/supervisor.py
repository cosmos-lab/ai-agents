from src.agents.supervisor import SupervisorAgent
from src.state import IncidentState


supervisor_agent = SupervisorAgent()


async def coordinate_agents(
    state: IncidentState,
) -> dict:
    result = await supervisor_agent.coordinate(
        state.get("incident_analysis", ""),
        state.get("root_cause_analysis", ""),
        state.get("services", []),
    )

    return {
        "supervisor_decision": result,
        "audit": [{
            "agent": "supervisor",
            "output": result,
        }],
    }


