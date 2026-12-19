import contextlib

from starlette.applications import Starlette
from starlette.routing import Route

from src.logging_config import logger
from src.runtime import (
    initialize_runtime,
    shutdown_runtime,
)
from src.routes.incidents import (
    handle_incident,
    approve_incident,
    incident_status,
)
from src.routes.system import (
    healthz,
    metrics_endpoint,
)


@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
    await initialize_runtime()

    try:
        yield
    finally:
        await shutdown_runtime()


app = Starlette(
    routes=[
        Route("/healthz", healthz, methods=["GET"]),
        Route("/metrics", metrics_endpoint, methods=["GET"]),
        Route("/incident", handle_incident, methods=["POST"]),
        Route(
            "/approval/{thread_id}",
            approve_incident,
            methods=["POST"],
        ),
        Route(
            "/incidents/{thread_id}",
            incident_status,
            methods=["GET"],
        ),
    ],
    lifespan=lifespan,
)


