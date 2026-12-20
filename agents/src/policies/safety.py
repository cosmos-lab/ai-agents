def validate_services(
    services: list[str],
    known_services: list[str],
) -> tuple[bool, str]:
    if not services:
        return False, "At least one service is required."

    if len(services) > 20:
        return False, "Too many services in one incident."

    allowed = set(known_services)

    unknown = [
        service
        for service in services
        if service not in allowed
    ]

    if unknown:
        return (
            False,
            f"Unknown services are not permitted: {unknown}",
        )

    return True, "Services passed validation."


