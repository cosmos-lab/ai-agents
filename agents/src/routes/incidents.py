
import asyncio
import logging
import time
import uuid

from langgraph.types import Command
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.auth import require_webhook_auth
from src.config import (
    MAX_INCIDENT_SERVICES,
    KNOWN_SERVICES,
)
from src.metrics import (
    INCIDENTS_TOTAL,
    INCIDENT_LATENCY,
)
from src.policies.approval import get_plan_id
from src.policies.safety import validate_services
from src.runtime import (
    get_graph,
    get_thread_config,
    acquire_thread_lock,
    release_thread_lock,
    is_thread_locked,
)
from src.service_discovery import extract_services
from src.state import IncidentState


logger = logging.getLogger("cosmos-agents")


def has_pending_interrupt(snapshot) -> bool:
    for task in getattr(snapshot, "tasks", ()) or ():
        if getattr(task, "interrupts", None):
            return True

    return False


def get_interrupt_pending_plan_ids(snapshot) -> set[str]:
    for task in getattr(snapshot, "tasks", ()) or ():
        for interrupt_item in (
            getattr(task, "interrupts", None) or ()
        ):
            value = getattr(interrupt_item, "value", None)

            if not isinstance(value, dict):
                continue

            pending_ids = value.get("pending_plan_ids")

            if isinstance(pending_ids, list):
                return {
                    item
                    for item in pending_ids
                    if isinstance(item, str)
                }

            plan_id = value.get("plan_id")

            if isinstance(plan_id, str):
                return {plan_id}

    return set()


def start_background_task(
    thread_id: str,
    coroutine,
) -> bool:
    try:
        task = asyncio.create_task(coroutine)
    except Exception:
        coroutine.close()
        logger.exception(
            "Could not create background task: %s",
            thread_id,
        )
        return False

    def cleanup(completed_task):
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
    lock_connection,
):
    try:
        graph = get_graph()
        config = get_thread_config(thread_id)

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
            graph = get_graph()
            config = get_thread_config(thread_id)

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

    finally:
        await release_thread_lock(
            lock_connection,
            thread_id,
        )


async def resume_workflow(
    thread_id: str,
    resume_value: dict,
    started_at: float,
    lock_connection,
):
    try:
        graph = get_graph()
        config = get_thread_config(thread_id)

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

        final_status = snapshot.values.get(
            "workflow_status",
            "COMPLETED",
        )

        INCIDENTS_TOTAL.labels(
            outcome=(
                "resumed"
                if final_status == "COMPLETED"
                else "resumed_incomplete"
            )
        ).inc()

        logger.info(
            "Resumed incident workflow finished: %s status=%s",
            thread_id,
            final_status,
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
            graph = get_graph()
            config = get_thread_config(thread_id)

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

    finally:
        await release_thread_lock(
            lock_connection,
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
        "policy_approved_plan_ids": [],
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

    lock_connection = None
    task_started = False

    try:
        get_graph()

        lock_connection = await acquire_thread_lock(
            thread_id
        )

        if lock_connection is None:
            return JSONResponse(
                {"error": "Could not acquire incident workflow lock"},
                status_code=503,
            )

        task_started = start_background_task(
            thread_id,
            run_workflow(
                initial_state,
                thread_id,
                trace_id,
                started_at,
                lock_connection,
            ),
        )

        if not task_started:
            return JSONResponse(
                {"error": "Could not start incident workflow"},
                status_code=503,
            )

        lock_connection = None

        return JSONResponse(
            {
                "decision": "ACCEPTED",
                "status": "RUNNING",
                "trace_id": trace_id,
                "thread_id": thread_id,
                "status_endpoint": f"/incidents/{thread_id}",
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

    finally:
        if lock_connection is not None:
            await release_thread_lock(
                lock_connection,
                thread_id,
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

    approved = payload.get("approved")

    if not isinstance(approved, bool):
        return JSONResponse(
            {
                "error": (
                    "The approved field must be true or false."
                )
            },
            status_code=400,
        )

    approved_plan_ids = payload.get(
        "approved_plan_ids",
        [],
    )

    if (
        not isinstance(approved_plan_ids, list)
        or not all(
            isinstance(plan_id, str) and plan_id.strip()
            for plan_id in approved_plan_ids
        )
    ):
        return JSONResponse(
            {
                "error": (
                    "approved_plan_ids must be a list of "
                    "non-empty strings."
                )
            },
            status_code=400,
        )

    if len(approved_plan_ids) != len(set(approved_plan_ids)):
        return JSONResponse(
            {
                "error": (
                    "Duplicate plan IDs are not allowed in one request."
                )
            },
            status_code=400,
        )

    plan_decisions = payload.get("plan_decisions")

    if plan_decisions is not None:
        if not isinstance(plan_decisions, dict) or not plan_decisions:
            return JSONResponse(
                {
                    "error": (
                        "plan_decisions must be a non-empty object "
                        "mapping plan IDs to boolean decisions."
                    )
                },
                status_code=400,
            )

        for plan_id, value in plan_decisions.items():
            if not isinstance(plan_id, str) or not plan_id.strip():
                return JSONResponse(
                    {"error": "plan_decisions contains an invalid plan ID"},
                    status_code=400,
                )

            if isinstance(value, bool):
                continue

            if (
                isinstance(value, dict)
                and isinstance(value.get("approved"), bool)
            ):
                continue

            return JSONResponse(
                {
                    "error": (
                        "Each plan_decisions value must be a boolean "
                        "or an object containing a boolean approved field."
                    )
                },
                status_code=400,
            )

    else:
        if not approved_plan_ids:
            return JSONResponse(
                {
                    "error": (
                        "Select at least one plan ID. Use "
                        "approved_plan_ids for one or more plans."
                    )
                },
                status_code=400,
            )

        plan_decisions = {
            plan_id: {
                "approved": approved,
                "reviewed_by": payload.get(
                    "reviewed_by",
                    "human",
                ),
                "comment": payload.get("comment", ""),
            }
            for plan_id in approved_plan_ids
        }

    normalized_decisions = {}

    for plan_id, value in plan_decisions.items():
        if isinstance(value, bool):
            normalized_decisions[plan_id] = {
                "approved": value,
                "reviewed_by": payload.get(
                    "reviewed_by",
                    "human",
                ),
                "comment": payload.get("comment", ""),
            }
        else:
            normalized_decisions[plan_id] = {
                "approved": value["approved"],
                "reviewed_by": value.get(
                    "reviewed_by",
                    payload.get("reviewed_by", "human"),
                ),
                "comment": value.get(
                    "comment",
                    payload.get("comment", ""),
                ),
            }

    plan_decisions = normalized_decisions

    lock_connection = None
    task_started = False

    try:
        graph = get_graph()
        config = get_thread_config(thread_id)

        lock_connection = await acquire_thread_lock(
            thread_id
        )

        if lock_connection is None:
            return JSONResponse(
                {
                    "error": (
                        "An operation is already running for this incident."
                    ),
                    "thread_id": thread_id,
                },
                status_code=409,
            )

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

        pending_plans = snapshot.values.get(
            "approval_required",
            [],
        )

        all_plan_ids = {
            plan.get("plan_id") or get_plan_id(plan)
            for plan in pending_plans
        }

        current_pending_ids = get_interrupt_pending_plan_ids(
            snapshot
        )

        if not current_pending_ids:
            current_pending_ids = all_plan_ids

        submitted_ids = set(plan_decisions)

        unknown_ids = submitted_ids - all_plan_ids

        if unknown_ids:
            return JSONResponse(
                {
                    "error": (
                        "One or more plan IDs do not belong to this "
                        "incident's approval requirements."
                    ),
                    "unknown_plan_ids": sorted(unknown_ids),
                },
                status_code=400,
            )

        already_decided_ids = submitted_ids - current_pending_ids

        if already_decided_ids:
            return JSONResponse(
                {
                    "error": (
                        "One or more plans have already received a "
                        "decision or are no longer awaiting approval."
                    ),
                    "already_decided_plan_ids": sorted(
                        already_decided_ids
                    ),
                    "pending_plan_ids": sorted(
                        current_pending_ids
                    ),
                },
                status_code=409,
            )

        resume_value = {
            "decisions": plan_decisions,
            "reviewed_by": payload.get(
                "reviewed_by",
                "human",
            ),
            "comment": payload.get("comment", ""),
        }

        task_started = start_background_task(
            thread_id,
            resume_workflow(
                thread_id,
                resume_value,
                time.perf_counter(),
                lock_connection,
            ),
        )

        if not task_started:
            return JSONResponse(
                {
                    "error": (
                        "Could not start approval workflow."
                    ),
                    "thread_id": thread_id,
                },
                status_code=503,
            )

        lock_connection = None

        approved_ids = [
            plan_id
            for plan_id, decision in plan_decisions.items()
            if decision["approved"] is True
        ]

        rejected_ids = [
            plan_id
            for plan_id, decision in plan_decisions.items()
            if decision["approved"] is False
        ]

        return JSONResponse(
            {
                "decision": (
                    "APPROVAL_ACCEPTED"
                    if approved_ids and not rejected_ids
                    else (
                        "REJECTION_ACCEPTED"
                        if rejected_ids and not approved_ids
                        else "DECISIONS_ACCEPTED"
                    )
                ),
                "approved_plan_ids": approved_ids,
                "rejected_plan_ids": rejected_ids,
                "submitted_plan_ids": list(plan_decisions),
                "remaining_plan_ids": sorted(
                    current_pending_ids - submitted_ids
                ),
                "status": "RUNNING",
                "thread_id": thread_id,
                "status_endpoint": f"/incidents/{thread_id}",
                "message": (
                    "Decision(s) accepted. The workflow will continue "
                    "only after every required plan has a decision."
                ),
            },
            status_code=202,
        )

    except Exception:
        logger.exception(
            "Could not process approval for incident: %s",
            thread_id,
        )

        return JSONResponse(
            {
                "error": "Could not process incident approval",
                "thread_id": thread_id,
            },
            status_code=500,
        )

    finally:
        if lock_connection is not None:
            await release_thread_lock(
                lock_connection,
                thread_id,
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
        active_task = await is_thread_locked(thread_id)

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
