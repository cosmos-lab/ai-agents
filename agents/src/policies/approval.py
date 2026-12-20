
from src.config import MAX_AUTO_APPROVE_COST


def requires_human_approval(plan: dict) -> bool:
    if plan.get("should_scale") is not True:
        return False

    try:
        replica_delta = int(plan.get("replica_delta", 0))
        cost = float(plan.get("hourly_cost_delta"))
        policy_limit = float(
            plan.get("policy_limit", MAX_AUTO_APPROVE_COST)
        )
    except (TypeError, ValueError):
        return True

    if replica_delta <= 0:
        return True

    if cost < 0:
        return True

    if cost > policy_limit:
        return True

    if cost > MAX_AUTO_APPROVE_COST:
        return True

    if plan.get("finops_approved") is not True:
        return True

    return False


def collect_approval_requirements(
    plans: list[dict],
) -> list[dict]:
    return [
        plan
        for plan in plans
        if requires_human_approval(plan)
    ]
