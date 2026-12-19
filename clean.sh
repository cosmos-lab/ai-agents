# 0. Wipe MicroK8s namespace & cached local images
microk8s kubectl delete namespace cosmos-ai --ignore-not-found
microk8s ctr images rm docker.io/localhost/cosmos-mcp:v1 docker.io/localhost/cosmos-orchestrator:v1 2>/dev/null || true

# 1. Stop and force-remove all Podman containers
podman stop -a -t 0 2>/dev/null || true
podman rm -a -f 2>/dev/null || true

# 2. Remove all Podman images
podman rmi -a -f 2>/dev/null || true

# 3. Remove unused volumes and custom networks
podman volume prune -f 2>/dev/null || true
podman network prune -f 2>/dev/null || true

# 4. Full system prune (clears any leftover build cache)
podman system prune -a --volumes -f

# 5. Verify everything is completely empty
podman ps -a
podman images
microk8s kubectl get pods -n cosmos-ai 2>/dev/null || true
