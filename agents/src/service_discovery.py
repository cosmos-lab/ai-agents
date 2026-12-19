import re

from src.config import KNOWN_SERVICES


def extract_services(payload: dict) -> list[str]:
    services = payload.get("services")

    if isinstance(services, str):
        services = [services]

    if isinstance(services, list):
        return list(
            dict.fromkeys(
                str(service).strip()
                for service in services
                if str(service).strip()
            )
        )

    service_name = payload.get("service_name")

    if service_name:
        return [str(service_name).strip()]

    alert_text = str(
        payload.get("alert_message")
        or payload.get("message")
        or ""
    )

    discovered = [
        service
        for service in KNOWN_SERVICES
        if re.search(
            rf"(?<![a-zA-Z0-9_-]){re.escape(service)}(?![a-zA-Z0-9_-])",
            alert_text,
            re.IGNORECASE,
        )
    ]

    return list(dict.fromkeys(discovered))


