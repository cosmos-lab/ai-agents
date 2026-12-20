from src.config import MIN_HA_REPLICAS


def validate_remediation_plan(
    plan: dict,
) -> tuple[bool, str]:
    if not plan.get("should_scale"):
        return False, "No remediation action requested."

    target = plan.get("target_replicas")

    if target is None:
        return False, "Target replica count is missing."

    try:
        target = int(target)
    except (TypeError, ValueError):
        return False, "Target replica count is invalid."

    if target < MIN_HA_REPLICAS:
        return (
            False,
            f"HA policy requires at least {MIN_HA_REPLICAS} replicas.",
        )

    if target > 1000:
        return False, "Target replica count exceeds safety limit."

    return True, "Remediation plan passed replica safety checks."


