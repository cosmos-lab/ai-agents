from pydantic import BaseModel, Field


class IncidentReport(BaseModel):
    trace_id: str
    status: str
    affected_services: list[str] = Field(default_factory=list)
    successful_actions: list[str] = Field(default_factory=list)
    failed_actions: list[str] = Field(default_factory=list)
    remaining_risks: list[str] = Field(default_factory=list)
    summary: str = ""


