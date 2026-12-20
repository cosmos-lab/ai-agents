from pydantic import BaseModel, Field


class RemediationPlan(BaseModel):
    service: str
    status: str
    should_scale: bool = False
    replica_delta: int | None = None
    target_replicas: int | None = None
    hourly_cost_delta: float | None = None
    finops_approved: bool = False
    reason: str = ""


class VerificationResult(BaseModel):
    service: str
    verified: bool
    observed_status: str = "UNKNOWN"
    details: str = ""


