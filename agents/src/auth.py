from starlette.requests import Request

from src.config import WEBHOOK_SECRET


def require_webhook_auth(request: Request) -> bool:
    if not WEBHOOK_SECRET:
        return True

    return (
        request.headers.get("Authorization")
        == f"Bearer {WEBHOOK_SECRET}"
    )


