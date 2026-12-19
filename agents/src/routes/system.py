from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from src.config import LLM_MODEL
from src.metrics import (
    get_metrics,
    get_metrics_content_type,
)
from src.runtime import incident_graph, postgres_pool


async def healthz(request: Request) -> JSONResponse:
    from src import runtime

    return JSONResponse(
        {
            "status": "ok",
            "model": LLM_MODEL,
            "langgraph": runtime.incident_graph is not None,
            "postgres": runtime.postgres_pool is not None,
        }
    )


async def metrics_endpoint(
    request: Request,
) -> Response:
    return Response(
        get_metrics(),
        media_type=get_metrics_content_type(),
    )


