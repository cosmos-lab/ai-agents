from pydantic import BaseModel, Field


class AgentAssessment(BaseModel):
    assessment: str
    concerns: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


