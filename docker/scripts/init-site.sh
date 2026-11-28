#!/usr/bin/env bash
set -euo pipefail

BENCH_DIR="/home/frappe/frappe-bench"
SITE_NAME="${SITE_NAME:-a2f.localhost}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"

cd "${BENCH_DIR}"

# MariaDB 11.8 client in frappe/erpnext:version-16 requires TLS by default,
# while the local db service (mariadb:10.11) runs without TLS.
umask 077
printf '[client]\nskip-ssl\n' > /home/frappe/.my.cnf
umask 022

# Ensure a2frappe is editable-installed and listed in apps.txt
/home/frappe/frappe-bench/apps/a2frappe/docker/scripts/install-editable.sh

# Create site idempotently if missing
if [[ ! -d "${BENCH_DIR}/sites/${SITE_NAME}" ]]; then
  echo "[create-site] Creating Frappe/ERPNext v16 site ${SITE_NAME}..."
  bench new-site "${SITE_NAME}" \
    --mariadb-user-host-login-scope='%' \
    --db-root-password="${DB_ROOT_PASSWORD}" \
    --admin-password="${ADMIN_PASSWORD}" \
    --install-app erpnext \
    --set-default
else
  echo "[create-site] Site ${SITE_NAME} already exists; skipping new-site."
  bench use "${SITE_NAME}" || true
fi

# Install a2frappe idempotently
if ! bench --site "${SITE_NAME}" list-apps | grep -qx "a2frappe"; then
  echo "[create-site] Installing a2frappe on ${SITE_NAME}..."
  bench --site "${SITE_NAME}" install-app a2frappe
else
  echo "[create-site] a2frappe already installed on ${SITE_NAME}."
fi

echo "[create-site] Running migrations on ${SITE_NAME}..."
bench --site "${SITE_NAME}" migrate

echo "[create-site] Enabling allow_tests on ${SITE_NAME}..."
bench --site "${SITE_NAME}" set-config allow_tests true

echo "[create-site] Seeding idempotent demo fixtures..."
bench --site "${SITE_NAME}" execute a2frappe.a2frappe.demo.seed.seed_demo

echo "[create-site] Done."
