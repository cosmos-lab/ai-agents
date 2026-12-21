import re

from src.config import KNOWN_SERVICES


def extract_services(payload: dict) -> list[str]:
    discovered = []

    services = payload.get("services")

    if isinstance(services, str):
        services = [services]

    if isinstance(services, list):
        discovered.extend(
            str(service).strip()
            for service in services
            if str(service).strip()
        )

    service_name = payload.get("service_name")

    if service_name:
        discovered.append(str(service_name).strip())

    alert_text = str(
        payload.get("alert_message")
        or payload.get("message")
        or ""
    )

    for service in KNOWN_SERVICES:
        if re.search(
            rf"(?<![a-zA-Z0-9_-]){re.escape(service)}(?![a-zA-Z0-9_-])",
            alert_text,
            re.IGNORECASE,
        ):
            discovered.append(service)

    allowed_services = {
        service.lower(): service
        for service in KNOWN_SERVICES
    }

    normalized = []

    for service in discovered:
        canonical = allowed_services.get(service.lower())

        if canonical and canonical not in normalized:
            normalized.append(canonical)

    return normalized
