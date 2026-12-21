#!/usr/bin/env bash
set -u

# 0. Wipe MicroK8s namespace & specific Cosmos cached images only
microk8s kubectl delete namespace cosmos-ai --ignore-not-found
microk8s ctr images rm docker.io/localhost/cosmos-mcp:v1 docker.io/localhost/cosmos-orchestrator:v1 2>/dev/null || true

# 1. Stop and force-remove all Podman containers
podman stop -a -t 0 2>/dev/null || true
podman rm -a -f 2>/dev/null || true

# 2. Keep existing Podman images (do NOT run `podman rmi -a -f`)

# 3. Remove unused custom networks only (volumes are NOT pruned)
podman network prune -f 2>/dev/null || true

# 4. Prune stopped containers, unused networks, and dangling images (no -a, no --volumes)
podman system prune -f

# 5. Verify state
podman ps -a
podman images
podman volume ls
microk8s kubectl get pods -n cosmos-ai 2>/dev/null || true