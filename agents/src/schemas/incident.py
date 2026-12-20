from pydantic import BaseModel, Field


class IncidentAnalysis(BaseModel):
    severity: str = "UNKNOWN"
    unhealthy_services: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    operational_risks: list[str] = Field(default_factory=list)
    investigation_steps: list[str] = Field(default_factory=list)


class RootCauseAnalysis(BaseModel):
    likely_root_cause: str = "UNKNOWN"
    supporting_evidence: list[str] = Field(default_factory=list)
    alternative_causes: list[str] = Field(default_factory=list)
    confidence: str = "LOW"
    investigation_steps: list[str] = Field(default_factory=list)
    potential_impact: str = "UNKNOWN"


