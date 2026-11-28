# a2frappe Docker Dev & Test Environment

Reproducible Frappe / ERPNext v16 stack (`frappe/erpnext:version-16`) with `a2frappe` bind-mounted in editable mode from the repository root for live development and integration testing.

## Services (`compose.yaml`)

- **`db`** (`mariadb:10.11`): ERPNext MariaDB database with UTF8MB4/Barracuda configuration.
- **`redis-cache` & `redis-queue`** (`redis:7-alpine`): Frappe cache, write-gate token store, and background job queues.
- **`configurator`**: One-shot container writing `sites/apps.txt` and `sites/common_site_config.json` (default site `a2f.localhost`).
- **`create-site`**: One-shot container that installs `a2frappe` in editable mode, creates `a2f.localhost` with `erpnext` + `a2frappe`, runs migrations, and executes `a2frappe.a2frappe.demo.seed.seed_demo`.
- **`backend`**: Frappe Gunicorn application server with the repository mounted at `/home/frappe/frappe-bench/apps/a2frappe`.
- **`frontend`**: Official ERPNext Nginx container listening on `http://localhost:8080` (`FRAPPE_SITE_NAME_HEADER=a2f.localhost`), proxying `/mcp` and `/api` to `backend:8000`.

## Quick Start

```bash
# 1. Optional: customize ports or passwords
cp docker/.env.example docker/.env

# 2. Boot the stack, create site a2f.localhost, and run idempotent demo seeding
./docker/scripts/bootstrap.sh up

# Or directly with Docker Compose:
docker compose -f docker/compose.yaml up -d
```

## Running Integration Tests

```bash
# Run live MCP Streamable HTTP + workflow E2E tests against http://localhost:8080/mcp
A2FRAPPE_RUN_INTEGRATION=1 pytest tests/integration/

# Or via bootstrap helper:
./docker/scripts/bootstrap.sh test
```

## Useful Commands

```bash
./docker/scripts/bootstrap.sh seed     # Re-run idempotent seed_demo()
./docker/scripts/bootstrap.sh token    # Print/mint test OAuth Bearer token JSON
./docker/scripts/bootstrap.sh logs     # Tail backend logs
./docker/scripts/bootstrap.sh down     # Stop containers (preserve volumes)
./docker/scripts/bootstrap.sh reset    # Stop containers and remove volumes
```

See [../docs/IMPLEMENTATION_PLAN.md](../docs/IMPLEMENTATION_PLAN.md) Section 3 for the full stack layout and verification plan.
