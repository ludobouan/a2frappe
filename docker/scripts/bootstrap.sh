#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOCKER_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${DOCKER_DIR}/.." && pwd)"
COMPOSE_FILE="${DOCKER_DIR}/compose.yaml"
ENV_FILE="${DOCKER_DIR}/.env"
ENV_EXAMPLE="${DOCKER_DIR}/.env.example"

detect_compose() {
  if docker compose version >/dev/null 2>&1; then
    echo "docker compose"
  elif command -v docker-compose >/dev/null 2>&1; then
    echo "docker-compose"
  else
    echo "[bootstrap] ERROR: neither 'docker compose' nor 'docker-compose' is available." >&2
    exit 1
  fi
}

ensure_env() {
  if [[ ! -f "${ENV_FILE}" && -f "${ENV_EXAMPLE}" ]]; then
    cp "${ENV_EXAMPLE}" "${ENV_FILE}"
    echo "[bootstrap] Created ${ENV_FILE} from .env.example"
  fi
}

require_docker_daemon() {
  if ! docker info >/dev/null 2>&1; then
    echo "[bootstrap] ERROR: Docker daemon is not running or inaccessible." >&2
    exit 1
  fi
}

compose_cmd() {
  local dc
  dc="$(detect_compose)"
  if [[ -f "${ENV_FILE}" ]]; then
    ${dc} --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" "$@"
  else
    ${dc} -f "${COMPOSE_FILE}" "$@"
  fi
}

wait_for_http() {
  local port="${HTTP_PORT:-8080}"
  local url="http://localhost:${port}/api/method/ping"
  echo "[bootstrap] Waiting for ${url}..."
  for _ in $(seq 1 60); do
    if curl -sf "${url}" >/dev/null 2>&1; then
      echo "[bootstrap] ERPNext v16 + a2frappe is up at http://localhost:${port}"
      return 0
    fi
    sleep 3
  done
  echo "[bootstrap] ERROR: Timed out waiting for ${url}" >&2
  return 1
}

ACTION="${1:-up}"
case "${ACTION}" in
  up)
    require_docker_daemon
    ensure_env
    compose_cmd up -d
    wait_for_http
    ;;
  seed)
    require_docker_daemon
    compose_cmd exec -T backend bench --site "${SITE_NAME:-a2f.localhost}" execute a2frappe.a2frappe.demo.seed.seed_demo
    ;;
  token)
    require_docker_daemon
    compose_cmd exec -T backend bench --site "${SITE_NAME:-a2f.localhost}" execute a2frappe.a2frappe.demo.seed.ensure_test_bearer_token
    ;;
  test)
    require_docker_daemon
    cd "${REPO_ROOT}"
    A2FRAPPE_RUN_INTEGRATION=1 A2FRAPPE_REQUIRE_LIVE=1 pytest tests/integration/
    ;;
  status)
    require_docker_daemon
    compose_cmd ps
    ;;
  logs)
    require_docker_daemon
    compose_cmd logs -f --tail=100 "${2:-backend}"
    ;;
  down)
    require_docker_daemon
    compose_cmd down
    ;;
  reset)
    require_docker_daemon
    compose_cmd down -v
    ;;
  *)
    echo "Usage: $0 {up|seed|token|test|status|logs [service]|down|reset}" >&2
    exit 2
    ;;
esac
