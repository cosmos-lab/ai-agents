
import asyncio
import logging
import time
import uuid

from langgraph.types import Command
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.auth import require_webhook_auth
from src.config import MAX_INCIDENT_SERVICES, KNOWN_SERVICES
from src.metrics import INCIDENTS_TOTAL, INCIDENT_LATENCY
from src.policies.safety import validate_services
from src.runtime import get_graph, get_thread_config
from src.service_discovery import extract_services
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")

workflow_tasks: dict[str, asyncio.Task] = {}


def has_pending_interrupt(snapshot) -> bool:
    for task in getattr(snapshot, "tasks", ()) or ():
        if getattr(task, "interrupts", None):
            return True

    return False


def start_background_task(
    thread_id: str,
    coroutine,
) -> bool:
    existing = workflow_tasks.get(thread_id)

    if existing and not existing.done():
        coroutine.close()
        return False

    task = asyncio.create_task(coroutine)
    workflow_tasks[thread_id] = task

    def cleanup(completed_task):
        if workflow_tasks.get(thread_id) is completed_task:
            workflow_tasks.pop(thread_id, None)

        try:
            completed_task.result()
        except asyncio.CancelledError:
            logger.warning(
                "Background workflow cancelled: %s",
                thread_id,
            )
        except Exception:
            logger.exception(
                "Background workflow task failed: %s",
                thread_id,
            )

    task.add_done_callback(cleanup)
    return True


async def run_workflow(
    initial_state: IncidentState,
    thread_id: str,
    trace_id: str,
    started_at: float,
):
    graph = get_graph()
    config = get_thread_config(thread_id)

    try:
        await graph.ainvoke(
            initial_state,
            config=config,
        )

        snapshot = await graph.aget_state(config)

        if has_pending_interrupt(snapshot):
            INCIDENTS_TOTAL.labels(
                outcome="pending_approval"
            ).inc()

            logger.info(
                "Incident waiting for human approval: %s",
                thread_id,
            )
            return

        if snapshot.next:
            logger.warning(
                "Workflow stopped with pending nodes but no approval interrupt: "
                "thread=%s next=%s",
                thread_id,
                snapshot.next,
            )

        duration = round(
            time.perf_counter() - started_at,
            3,
        )

        INCIDENT_LATENCY.observe(duration)

        final_status = snapshot.values.get(
            "workflow_status",
            "COMPLETED",
        )

        INCIDENTS_TOTAL.labels(
            outcome=(
                "completed"
                if final_status == "COMPLETED"
                else "failed"
            )
        ).inc()

        logger.info(
            "Incident workflow finished: %s status=%s duration=%.3f",
            thread_id,
            final_status,
            duration,
        )

    except Exception as exc:
        logger.exception(
            "Incident workflow failed: %s",
            trace_id,
        )

        INCIDENTS_TOTAL.labels(
            outcome="error"
        ).inc()

        try:
            await graph.aupdate_state(
                config,
                {
                    "workflow_status": "FAILED",
                    "error": str(exc),
                },
            )
        except Exception:
            logger.exception(
                "Could not save failed workflow status: %s",
                thread_id,
            )


async def resume_workflow(
    thread_id: str,
    resume_value: dict,
    started_at: float,
):
    graph = get_graph()
    config = get_thread_config(thread_id)

    try:
        await graph.ainvoke(
            Command(resume=resume_value),
            config=config,
        )

        snapshot = await graph.aget_state(config)

        if has_pending_interrupt(snapshot):
            logger.info(
                "Incident still waiting for approval: %s",
                thread_id,
            )
            return

        duration = round(
            time.perf_counter() - started_at,
            3,
        )

        INCIDENT_LATENCY.observe(duration)

        INCIDENTS_TOTAL.labels(
            outcome="resumed"
        ).inc()

        logger.info(
            "Resumed incident workflow finished: %s",
            thread_id,
        )

    except Exception as exc:
        logger.exception(
            "Approval resume failed: %s",
            thread_id,
        )

        INCIDENTS_TOTAL.labels(
            outcome="error"
        ).inc()

        try:
            await graph.aupdate_state(
                config,
                {
                    "workflow_status": "FAILED",
                    "error": str(exc),
                },
            )
        except Exception:
            logger.exception(
                "Could not save failed approval status: %s",
                thread_id,
            )


async def handle_incident(
    request: Request,
) -> JSONResponse:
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

    if len(services) > MAX_INCIDENT_SERVICES:
        return JSONResponse(
            {
                "error": (
                    f"Maximum services per incident is "
                    f"{MAX_INCIDENT_SERVICES}."
                )
            },
            status_code=400,
        )

    valid, reason = validate_services(
        services,
        KNOWN_SERVICES,
    )

    if not valid:
        return JSONResponse(
            {"error": reason},
            status_code=400,
        )

    trace_id = (
        request.headers.get("X-Trace-ID")
        or str(uuid.uuid4())
    )

    thread_id = str(uuid.uuid4())
    started_at = time.perf_counter()

    initial_state: IncidentState = {
        "trace_id": trace_id,
        "services": services,
        "metrics": {},
        "incident_analysis": "",
        "supervisor_decision": {},
        "plans": [],
        "approval_required": [],
        "approval_decision": {},
        "policy_blocked": [],
        "remediation_results": [],
        "verification_results": [],
        "results": [],
        "summary": "",
        "audit": [],
        "retry_count": 0,
        "workflow_status": "RUNNING",
    }

    try:
        get_graph()

        started = start_background_task(
            thread_id,
            run_workflow(
                initial_state,
                thread_id,
                trace_id,
                started_at,
            ),
        )

        if not started:
            return JSONResponse(
                {"error": "Could not start incident workflow"},
                status_code=503,
            )

        return JSONResponse(
            {
                "decision": "ACCEPTED",
                "status": "RUNNING",
                "trace_id": trace_id,
                "thread_id": thread_id,
                "status_endpoint": (
                    f"/incidents/{thread_id}"
                ),
                "message": (
                    "Incident accepted. Background workflow started."
                ),
            },
            status_code=202,
            headers={"X-Trace-ID": trace_id},
        )

    except Exception as exc:
        logger.exception(
            "Could not start incident workflow: %s",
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

    if not has_pending_interrupt(snapshot):
        return JSONResponse(
            {
                "error": (
                    "This incident is not waiting for human approval "
                    "or has already completed."
                ),
                "thread_id": thread_id,
                "next_nodes": list(snapshot.next),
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

    started = start_background_task(
        thread_id,
        resume_workflow(
            thread_id,
            resume_value,
            time.perf_counter(),
        ),
    )

    if not started:
        return JSONResponse(
            {
                "error": "An operation is already running for this incident",
                "thread_id": thread_id,
            },
            status_code=409,
        )

    return JSONResponse(
        {
            "decision": (
                "APPROVAL_ACCEPTED"
                if approved
                else "REJECTION_ACCEPTED"
            ),
            "status": "RUNNING",
            "thread_id": thread_id,
            "status_endpoint": (
                f"/incidents/{thread_id}"
            ),
            "message": (
                "Approval decision accepted. "
                "Workflow resumption started in the background."
            ),
        },
        status_code=202,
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

        values = snapshot.values
        pending_interrupt = has_pending_interrupt(snapshot)
        active_task = (
            thread_id in workflow_tasks
            and not workflow_tasks[thread_id].done()
        )

        if pending_interrupt:
            status = "PENDING_APPROVAL"
        elif active_task:
            status = "RUNNING"
        elif snapshot.next:
            status = "RUNNING"
        else:
            status = values.get(
                "workflow_status",
                "COMPLETED",
            )

        return JSONResponse(
            {
                "thread_id": thread_id,
                "trace_id": values.get("trace_id"),
                "status": status,
                "next_nodes": list(snapshot.next),
                "services": values.get("services", []),
                "metrics": values.get("metrics", {}),
                "incident_analysis": values.get(
                    "incident_analysis",
                    "",
                ),
                "supervisor_decision": values.get(
                    "supervisor_decision",
                    {},
                ),
                "plans": values.get("plans", []),
                "approval_required": values.get(
                    "approval_required",
                    [],
                ),
                "approval_decision": values.get(
                    "approval_decision",
                    {},
                ),
                "policy_blocked": values.get(
                    "policy_blocked",
                    [],
                ),
                "remediation_results": values.get(
                    "remediation_results",
                    [],
                ),
                "results": values.get("results", []),
                "verification_results": values.get(
                    "verification_results",
                    [],
                ),
                "summary": values.get("summary", ""),
                "error": values.get("error"),
                "audit": values.get("audit", []),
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
