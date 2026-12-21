import contextlib
import json
import logging
import os

import uvicorn
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("cosmos-mcp")

mcp = MCPServer("CosmosOpsMCP", version="1.1.0")

EXECUTION_MODE = os.getenv("EXECUTION_MODE", "simulated").lower()
TARGET_NAMESPACE = os.getenv("TARGET_NAMESPACE", "default")
MAX_AUTO_APPROVE_COST = float(os.getenv("MAX_AUTO_APPROVE_COST", "300.0"))
MIN_HA_REPLICAS = int(os.getenv("MIN_HA_REPLICAS", "2"))
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv(
        "ALLOWED_HOSTS",
        "127.0.0.1:*,localhost:*,cosmos-mcp:*,cosmos-mcp.cosmos-ai.svc.cluster.local:*",
    ).split(",")
    if host.strip()
]

MCP_TOOL_CALLS = Counter(
    "cosmos_mcp_tool_calls_total",
    "Total MCP tool invocations",
    ["tool", "status"],
)

CLUSTER_STATE = {
    "payment-gateway": {
        "cpu_percent": 92,
        "error_rate": 4.8,
        "replicas": 2,
        "cost_per_replica": 120.0,
    },
    "auth-api": {
        "cpu_percent": 35,
        "error_rate": 0.01,
        "replicas": 3,
        "cost_per_replica": 80.0,
    },
    "ml-inference": {
        "cpu_percent": 96,
        "error_rate": 7.2,
        "replicas": 4,
        "cost_per_replica": 450.0,
    },
    "reporting-worker": {
        "cpu_percent": 12,
        "error_rate": 0.0,
        "replicas": 5,
        "cost_per_replica": 100.0,
    },
    "payment-worker": {
        "cpu_percent": 96,
        "error_rate": 7.2,
        "replicas": 4,
        "cost_per_replica": 450.0,
    },
}

SERVICE_COST_CATALOG = {
    "payment-gateway": 120.0,
    "auth-api": 80.0,
    "ml-inference": 450.0,
    "reporting-worker": 100.0,
    "payment-worker": 450.0,
}


def _get_k8s_apps_client():
    from kubernetes import client, config

    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()

    return client.AppsV1Api()


def _get_k8s_core_client():
    from kubernetes import client, config

    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()

    return client.CoreV1Api()


@mcp.tool()
def get_service_metrics(service_name: str) -> dict:
    """Fetch service health indicators and replica counts."""
    if EXECUTION_MODE == "kubernetes":
        try:
            apps_v1 = _get_k8s_apps_client()
            deployment = apps_v1.read_namespaced_deployment(
                name=service_name,
                namespace=TARGET_NAMESPACE,
            )
            replicas = deployment.spec.replicas or 0
            ready = deployment.status.ready_replicas or 0
            cpu_percent = 90 if ready < replicas else 35
            error_rate = 5.0 if ready < replicas else 0.01
            status = (
                "CRITICAL"
                if cpu_percent >= 80 or error_rate >= 1.0
                else "UNDERUTILIZED"
                if cpu_percent <= 25 and replicas > MIN_HA_REPLICAS
                else "HEALTHY"
            )

            MCP_TOOL_CALLS.labels(
                tool="get_service_metrics",
                status="ok",
            ).inc()

            return {
                "service": service_name,
                "namespace": TARGET_NAMESPACE,
                "mode": "kubernetes",
                "status": status,
                "min_ha_replicas": MIN_HA_REPLICAS,
                "cpu_percent": cpu_percent,
                "error_rate": error_rate,
                "replicas": replicas,
                "ready_replicas": ready,
                "cost_per_replica": SERVICE_COST_CATALOG.get(
                    service_name,
                    100.0,
                ),
                "metrics_source": "readiness_estimate",
            }
        except Exception as exc:
            MCP_TOOL_CALLS.labels(
                tool="get_service_metrics",
                status="error",
            ).inc()
            logger.exception("Unable to retrieve metrics for %s", service_name)
            return {
                "error": f"Kubernetes lookup failed for '{service_name}': {exc}"
            }

    if service_name not in CLUSTER_STATE:
        MCP_TOOL_CALLS.labels(
            tool="get_service_metrics",
            status="not_found",
        ).inc()
        return {"error": f"Unknown service '{service_name}'"}

    metrics = CLUSTER_STATE[service_name]

    if metrics["cpu_percent"] >= 80 or metrics["error_rate"] >= 1.0:
        status = "CRITICAL"
    elif (
        metrics["cpu_percent"] <= 25
        and metrics["replicas"] > MIN_HA_REPLICAS
    ):
        status = "UNDERUTILIZED"
    else:
        status = "HEALTHY"

    MCP_TOOL_CALLS.labels(
        tool="get_service_metrics",
        status="ok",
    ).inc()

    return {
        "service": service_name,
        "mode": "simulated",
        "status": status,
        "min_ha_replicas": MIN_HA_REPLICAS,
        **metrics,
    }


@mcp.tool()
def get_deployment_status(service_name: str) -> dict:
    """Get desired, updated, available, and ready deployment replica status."""
    if EXECUTION_MODE != "kubernetes":
        metrics = CLUSTER_STATE.get(service_name)
        if metrics is None:
            MCP_TOOL_CALLS.labels(
                tool="get_deployment_status",
                status="not_found",
            ).inc()
            return {"error": f"Unknown service '{service_name}'"}

        replicas = metrics["replicas"]
        MCP_TOOL_CALLS.labels(
            tool="get_deployment_status",
            status="ok",
        ).inc()

        return {
            "service": service_name,
            "namespace": TARGET_NAMESPACE,
            "mode": "simulated",
            "replicas": replicas,
            "ready_replicas": replicas,
            "updated_replicas": replicas,
            "available_replicas": replicas,
            "unavailable_replicas": 0,
            "healthy": True,
        }

    try:
        deployment = _get_k8s_apps_client().read_namespaced_deployment(
            name=service_name,
            namespace=TARGET_NAMESPACE,
        )

        desired = deployment.spec.replicas or 0
        ready = deployment.status.ready_replicas or 0
        updated = deployment.status.updated_replicas or 0
        available = deployment.status.available_replicas or 0
        unavailable = deployment.status.unavailable_replicas or 0

        MCP_TOOL_CALLS.labels(
            tool="get_deployment_status",
            status="ok",
        ).inc()

        return {
            "service": service_name,
            "namespace": TARGET_NAMESPACE,
            "mode": "kubernetes",
            "replicas": desired,
            "ready_replicas": ready,
            "updated_replicas": updated,
            "available_replicas": available,
            "unavailable_replicas": unavailable,
            "healthy": desired > 0 and ready >= desired,
        }
    except Exception as exc:
        MCP_TOOL_CALLS.labels(
            tool="get_deployment_status",
            status="error",
        ).inc()
        logger.exception("Unable to retrieve deployment status for %s", service_name)
        return {
            "error": f"Deployment status lookup failed for '{service_name}': {exc}"
        }


@mcp.tool()
def get_pod_health(service_name: str) -> dict:
    """Get pod readiness, phase, restart counts, and container status."""
    if EXECUTION_MODE != "kubernetes":
        metrics = CLUSTER_STATE.get(service_name)
        if metrics is None:
            MCP_TOOL_CALLS.labels(
                tool="get_pod_health",
                status="not_found",
            ).inc()
            return {"error": f"Unknown service '{service_name}'"}

        MCP_TOOL_CALLS.labels(
            tool="get_pod_health",
            status="ok",
        ).inc()

        return {
            "service": service_name,
            "namespace": TARGET_NAMESPACE,
            "mode": "simulated",
            "pod_health_available": False,
            "message": "Pod-level health is unavailable in simulated mode.",
        }

    try:
        pods = _get_k8s_core_client().list_namespaced_pod(
            namespace=TARGET_NAMESPACE,
            label_selector=f"app={service_name}",
        )

        pod_results = []

        for pod in pods.items:
            container_statuses = pod.status.container_statuses or []
            containers = []

            for container in container_statuses:
                state = "unknown"
                if container.state:
                    if container.state.running:
                        state = "running"
                    elif container.state.waiting:
                        state = "waiting"
                    elif container.state.terminated:
                        state = "terminated"

                containers.append(
                    {
                        "name": container.name,
                        "ready": container.ready,
                        "restart_count": container.restart_count,
                        "state": state,
                        "reason": (
                            container.state.waiting.reason
                            if container.state and container.state.waiting
                            else None
                        ),
                    }
                )

            pod_results.append(
                {
                    "name": pod.metadata.name,
                    "phase": pod.status.phase,
                    "pod_ip": pod.status.pod_ip,
                    "node_name": pod.spec.node_name,
                    "ready": bool(pod.status.conditions)
                    and any(
                        condition.type == "Ready"
                        and condition.status == "True"
                        for condition in pod.status.conditions
                    ),
                    "containers": containers,
                }
            )

        MCP_TOOL_CALLS.labels(
            tool="get_pod_health",
            status="ok",
        ).inc()

        return {
            "service": service_name,
            "namespace": TARGET_NAMESPACE,
            "mode": "kubernetes",
            "pod_count": len(pod_results),
            "pods": pod_results,
        }
    except Exception as exc:
        MCP_TOOL_CALLS.labels(
            tool="get_pod_health",
            status="error",
        ).inc()
        logger.exception("Unable to retrieve pod health for %s", service_name)
        return {
            "error": f"Pod health lookup failed for '{service_name}': {exc}"
        }


@mcp.tool()
def get_kubernetes_events(service_name: str, limit: int = 30) -> dict:
    """Get recent Kubernetes events related to a deployment and its pods."""
    limit = max(1, min(limit, 100))

    if EXECUTION_MODE != "kubernetes":
        if service_name not in CLUSTER_STATE:
            MCP_TOOL_CALLS.labels(
                tool="get_kubernetes_events",
                status="not_found",
            ).inc()
            return {"error": f"Unknown service '{service_name}'"}

        MCP_TOOL_CALLS.labels(
            tool="get_kubernetes_events",
            status="ok",
        ).inc()

        return {
            "service": service_name,
            "namespace": TARGET_NAMESPACE,
            "mode": "simulated",
            "events_available": False,
            "events": [],
        }

    try:
        core_v1 = _get_k8s_core_client()

        pods = core_v1.list_namespaced_pod(
            namespace=TARGET_NAMESPACE,
            label_selector=f"app={service_name}",
        )

        pod_names = {
            pod.metadata.name
            for pod in pods.items
            if pod.metadata and pod.metadata.name
        }

        events = core_v1.list_namespaced_event(
            namespace=TARGET_NAMESPACE,
        )

        matching_events = []

        for event in events.items:
            involved_object = event.involved_object
            if not involved_object:
                continue

            if (
                involved_object.name != service_name
                and involved_object.name not in pod_names
            ):
                continue

            matching_events.append(
                {
                    "type": event.type,
                    "reason": event.reason,
                    "message": event.message,
                    "object_kind": involved_object.kind,
                    "object_name": involved_object.name,
                    "count": event.count,
                    "first_timestamp": (
                        event.first_timestamp.isoformat()
                        if event.first_timestamp
                        else None
                    ),
                    "last_timestamp": (
                        event.last_timestamp.isoformat()
                        if event.last_timestamp
                        else None
                    ),
                }
            )

        matching_events.sort(
            key=lambda item: item["last_timestamp"] or "",
            reverse=True,
        )

        MCP_TOOL_CALLS.labels(
            tool="get_kubernetes_events",
            status="ok",
        ).inc()

        return {
            "service": service_name,
            "namespace": TARGET_NAMESPACE,
            "mode": "kubernetes",
            "event_count": len(matching_events),
            "events": matching_events[:limit],
        }
    except Exception as exc:
        MCP_TOOL_CALLS.labels(
            tool="get_kubernetes_events",
            status="error",
        ).inc()
        logger.exception("Unable to retrieve events for %s", service_name)
        return {
            "error": f"Kubernetes event lookup failed for '{service_name}': {exc}"
        }


@mcp.tool()
def calculate_remediation_cost(
    service_name: str,
    replica_delta: int,
) -> dict:
    """Calculate hourly cost impact and enforce the minimum HA replica policy."""
    current = get_service_metrics(service_name)

    if "error" in current:
        return current

    target_replicas = current["replicas"] + replica_delta

    if target_replicas < MIN_HA_REPLICAS:
        MCP_TOOL_CALLS.labels(
            tool="calculate_remediation_cost",
            status="blocked",
        ).inc()

        return {
            "service": service_name,
            "finops_approved": False,
            "reason": (
                f"HA Policy Violation: Cannot scale below "
                f"{MIN_HA_REPLICAS} minimum replicas."
            ),
        }

    cost_delta = current["cost_per_replica"] * replica_delta
    new_total = current["cost_per_replica"] * target_replicas
    approved = cost_delta <= MAX_AUTO_APPROVE_COST

    MCP_TOOL_CALLS.labels(
        tool="calculate_remediation_cost",
        status="approved" if approved else "blocked",
    ).inc()

    return {
        "service": service_name,
        "replica_delta": replica_delta,
        "target_replicas": target_replicas,
        "hourly_cost_delta": cost_delta,
        "new_total_hourly_cost": new_total,
        "finops_approved": approved,
        "policy_limit": MAX_AUTO_APPROVE_COST,
    }


@mcp.tool()
def scale_deployment(
    service_name: str,
    target_replicas: int,
) -> str:
    """Scale a Kubernetes deployment up or down to match demand."""
    if target_replicas < MIN_HA_REPLICAS:
        MCP_TOOL_CALLS.labels(
            tool="scale_deployment",
            status="blocked",
        ).inc()

        return (
            f"BLOCKED: Cannot scale '{service_name}' "
            f"below {MIN_HA_REPLICAS} replicas."
        )

    if EXECUTION_MODE == "kubernetes":
        try:
            apps_v1 = _get_k8s_apps_client()
            body = {"spec": {"replicas": target_replicas}}

            apps_v1.patch_namespaced_deployment_scale(
                name=service_name,
                namespace=TARGET_NAMESPACE,
                body=body,
            )

            MCP_TOOL_CALLS.labels(
                tool="scale_deployment",
                status="ok",
            ).inc()

            logger.info(
                json.dumps(
                    {
                        "event": "SIEM_AUDIT",
                        "action": "k8s_scale",
                        "service": service_name,
                        "replicas": target_replicas,
                    }
                )
            )

            return (
                f"K8S SCALED: Deployment '{service_name}' in namespace "
                f"'{TARGET_NAMESPACE}' patched to {target_replicas} replicas."
            )
        except Exception as exc:
            MCP_TOOL_CALLS.labels(
                tool="scale_deployment",
                status="error",
            ).inc()
            logger.exception("Unable to scale deployment %s", service_name)
            return (
                f"FAILED: Kubernetes scale error for "
                f"'{service_name}': {exc}"
            )

    if service_name not in CLUSTER_STATE:
        MCP_TOOL_CALLS.labels(
            tool="scale_deployment",
            status="not_found",
        ).inc()

        return f"FAILED: Service '{service_name}' not found."

    old = CLUSTER_STATE[service_name]["replicas"]
    CLUSTER_STATE[service_name]["replicas"] = target_replicas
    CLUSTER_STATE[service_name]["cpu_percent"] = (
        18 if target_replicas > old else 38
    )
    CLUSTER_STATE[service_name]["error_rate"] = 0.05
    direction = "UP" if target_replicas > old else "DOWN"

    MCP_TOOL_CALLS.labels(
        tool="scale_deployment",
        status="ok",
    ).inc()

    logger.info(
        json.dumps(
            {
                "event": "SIEM_AUDIT",
                "action": "simulated_scale",
                "service": service_name,
                "from": old,
                "to": target_replicas,
            }
        )
    )

    return (
        f"SCALED {direction}: '{service_name}' adjusted "
        f"from {old} -> {target_replicas} replicas."
    )


class AuthAndTraceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path in ("/healthz", "/readyz", "/metrics"):
            return await call_next(request)

        if MCP_AUTH_TOKEN:
            auth_header = request.headers.get("Authorization", "")
            if auth_header != f"Bearer {MCP_AUTH_TOKEN}":
                return JSONResponse(
                    {"error": "Unauthorized MCP client"},
                    status_code=401,
                )

        trace_id = request.headers.get("X-Trace-ID", "none")
        logger.info(
            "MCP request path=%s trace_id=%s",
            request.url.path,
            trace_id,
        )

        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        return response


async def healthz(request):
    return JSONResponse(
        {
            "status": "ok",
            "service": "cosmos-mcp-server",
            "mode": EXECUTION_MODE,
        }
    )


async def metrics_endpoint(request):
    return Response(
        generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=ALLOWED_HOSTS,
)

mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=security,
)


@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
    async with mcp.session_manager.run():
        yield


app = Starlette(
    routes=[
        Route("/healthz", healthz),
        Route("/readyz", healthz),
        Route("/metrics", metrics_endpoint),
        Mount("/", app=mcp_app),
    ],
    lifespan=lifespan,
)

app.add_middleware(AuthAndTraceMiddleware)


def main():
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("MCP_PORT", "8080")),
    )


if __name__ == "__main__":
    main()
