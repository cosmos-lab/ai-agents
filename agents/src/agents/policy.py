from src.policies.approval import (
    collect_approval_requirements,
)
from src.policies.remediation import (
    validate_remediation_plan,
)


class PolicyAgent:
    name = "policy_agent"

    def evaluate(
        self,
        plans: list[dict],
    ) -> dict:
        approved_for_execution = []
        blocked = []

        for plan in plans:
            valid, reason = validate_remediation_plan(plan)

            if not valid:
                blocked.append({
                    **plan,
                    "policy_reason": reason,
                })
                continue

            approved_for_execution.append(plan)

        approval_required = collect_approval_requirements(
            approved_for_execution
        )

        return {
            "approved_for_execution": approved_for_execution,
            "approval_required": approval_required,
            "blocked": blocked,
        }


