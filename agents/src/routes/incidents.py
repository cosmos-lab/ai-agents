
import logging
import time
import uuid

from langgraph.types import Command
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.auth import require_webhook_auth
from src.metrics import INCIDENTS_TOTAL, INCIDENT_LATENCY
from src.runtime import get_graph, get_thread_config
from src.service_discovery import extract_services
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


async def handle_incident(request: Request) -> JSONResponse:
    if not require_webhook_auth(request):
        return JSONResponse(
            {"error": "Invalid webhook credentials"},
            status_code=401,
        )

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "Request body must be valid JSON"},
            status_code=400,
        )

    if not isinstance(payload, dict):
        return JSONResponse(
            {"error": "Request body must be a JSON object"},
            status_code=400,
        )

    services = extract_services(payload)

    if not services:
        return JSONResponse(
            {
                "error": (
                    "No service identified. Provide service_name, "
                    "services, or an alert_message containing a "
                    "known service name."
                )
            },
            status_code=400,
        )

    trace_id = (
        request.headers.get("X-Trace-ID")
        or str(uuid.uuid4())
    )

    thread_id = str(uuid.uuid4())
    start_time = time.perf_counter()

    initial_state: IncidentState = {
        "trace_id": trace_id,
        "services": services,
        "metrics": {},
        "plans": [],
        "approval_required": [],
        "approval_decision": {},
        "audit": [],
        "results": [],
        "summary": "",
    }

    try:
        graph = get_graph()
        config = get_thread_config(thread_id)

        result = await graph.ainvoke(
            initial_state,
            config=config,
        )

        snapshot = await graph.aget_state(config)

        duration = round(
            time.perf_counter() - start_time,
            3,
        )

        INCIDENT_LATENCY.observe(duration)

        if snapshot.next:
            INCIDENTS_TOTAL.labels(
                outcome="pending_approval"
            ).inc()

            return JSONResponse(
                {
                    "decision": "PENDING_HUMAN_APPROVAL",
                    "trace_id": trace_id,
                    "thread_id": thread_id,
                    "duration_sec": duration,
                    "approval_required": result.get(
                        "approval_required",
                        [],
                    ),
                    "approval_endpoint": (
                        f"/approval/{thread_id}"
                    ),
                    "message": (
                        "Workflow paused. Submit a human approval "
                        "decision to resume this incident."
                    ),
                    "audit": result.get("audit", []),
                },
                status_code=202,
                headers={"X-Trace-ID": trace_id},
            )

        INCIDENTS_TOTAL.labels(
            outcome="completed"
        ).inc()

        return JSONResponse(
            {
                "decision": "COMPLETED",
                "trace_id": trace_id,
                "thread_id": thread_id,
                "duration_sec": duration,
                "summary": result.get("summary", ""),
                "results": result.get("results", []),
                "audit": result.get("audit", []),
            },
            headers={"X-Trace-ID": trace_id},
        )

    except Exception as exc:
        logger.exception(
            "Incident processing failed: %s",
            trace_id,
        )

        INCIDENTS_TOTAL.labels(
            outcome="error"
        ).inc()

        return JSONResponse(
            {
                "decision": "ERROR",
                "trace_id": trace_id,
                "thread_id": thread_id,
                "error": str(exc),
            },
            status_code=500,
        )


async def approve_incident(
    request: Request,
) -> JSONResponse:
    if not require_webhook_auth(request):
        return JSONResponse(
            {"error": "Invalid approval credentials"},
            status_code=401,
        )

    thread_id = request.path_params["thread_id"]

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "Request body must be valid JSON"},
            status_code=400,
        )

    if not isinstance(payload, dict):
        return JSONResponse(
            {"error": "Request body must be a JSON object"},
            status_code=400,
        )

    if not isinstance(payload.get("approved"), bool):
        return JSONResponse(
            {
                "error": (
                    "The approved field must be true or false."
                )
            },
            status_code=400,
        )

    graph = get_graph()
    config = get_thread_config(thread_id)

    try:
        snapshot = await graph.aget_state(config)
    except Exception:
        logger.exception(
            "Could not retrieve workflow state for %s",
            thread_id,
        )

        return JSONResponse(
            {"error": "Could not retrieve workflow state"},
            status_code=500,
        )

    if not snapshot.values:
        return JSONResponse(
            {"error": "Incident thread not found"},
            status_code=404,
        )

    if not snapshot.next:
        return JSONResponse(
            {
                "error": (
                    "This incident is not waiting for approval "
                    "or has already completed."
                ),
                "thread_id": thread_id,
            },
            status_code=409,
        )

    approved = payload["approved"]

    resume_value = {
        "approved": approved,
        "reviewed_by": payload.get(
            "reviewed_by",
            "human",
        ),
        "comment": payload.get("comment", ""),
    }

    try:
        result = await graph.ainvoke(
            Command(resume=resume_value),
            config=config,
        )

        new_snapshot = await graph.aget_state(config)

        if new_snapshot.next:
            return JSONResponse(
                {
                    "decision": "PENDING_HUMAN_APPROVAL",
                    "thread_id": thread_id,
                    "message": (
                        "Workflow remains paused and requires "
                        "another approval decision."
                    ),
                },
                status_code=202,
            )

        INCIDENTS_TOTAL.labels(
            outcome="resumed"
        ).inc()

        return JSONResponse(
            {
                "decision": (
                    "APPROVED_AND_RESUMED"
                    if approved
                    else "REJECTED_AND_RESUMED"
                ),
                "thread_id": thread_id,
                "trace_id": result.get("trace_id"),
                "summary": result.get("summary", ""),
                "results": result.get("results", []),
                "audit": result.get("audit", []),
            }
        )

    except Exception as exc:
        logger.exception(
            "Approval resume failed for %s",
            thread_id,
        )

        return JSONResponse(
            {
                "error": "Failed to resume incident workflow",
                "thread_id": thread_id,
                "details": str(exc),
            },
            status_code=500,
        )


async def incident_status(
    request: Request,
) -> JSONResponse:
    if not require_webhook_auth(request):
        return JSONResponse(
            {"error": "Invalid credentials"},
            status_code=401,
        )

    thread_id = request.path_params["thread_id"]
    graph = get_graph()
    config = get_thread_config(thread_id)

    try:
        snapshot = await graph.aget_state(config)

        if not snapshot.values:
            return JSONResponse(
                {"error": "Incident thread not found"},
                status_code=404,
            )

        return JSONResponse(
            {
                "thread_id": thread_id,
                "trace_id": snapshot.values.get("trace_id"),
                "status": (
                    "PENDING_APPROVAL"
                    if snapshot.next
                    else "COMPLETED"
                ),
                "next_nodes": list(snapshot.next),
                "services": snapshot.values.get(
                    "services",
                    [],
                ),
                "approval_required": snapshot.values.get(
                    "approval_required",
                    [],
                ),
                "results": snapshot.values.get(
                    "results",
                    [],
                ),
                "summary": snapshot.values.get(
                    "summary",
                    "",
                ),
            }
        )

    except Exception as exc:
        logger.exception(
            "Status lookup failed for %s",
            thread_id,
        )

        return JSONResponse(
            {
                "error": "Could not retrieve incident status",
                "details": str(exc),
            },
            status_code=500,
        )
