#!/usr/bin/env bash
set -euo pipefail

BENCH_DIR="/home/frappe/frappe-bench"
APP_DIR="${BENCH_DIR}/apps/a2frappe"
PIP_BIN="${BENCH_DIR}/env/bin/pip"
PY_BIN="${BENCH_DIR}/env/bin/python"

if [[ ! -d "${APP_DIR}" ]]; then
  echo "[a2frappe] ERROR: mounted app directory not found at ${APP_DIR}" >&2
  exit 1
fi

# Install editable a2frappe into the container's bench virtualenv without network access.
if ! "${PIP_BIN}" install --no-deps --no-build-isolation --no-index -e "${APP_DIR}" >/dev/null 2>&1; then
  SITE_PACKAGES="$("${PY_BIN}" -c 'import site; print(site.getsitepackages()[0])')"
  echo "${APP_DIR}" > "${SITE_PACKAGES}/a2frappe.pth"
fi

# Verify package is importable.
"${PY_BIN}" -c "import a2frappe"

# Ensure a2frappe is registered in sites/apps.txt.
APPS_TXT="${BENCH_DIR}/sites/apps.txt"
if [[ -f "${APPS_TXT}" ]]; then
  if ! grep -qx "a2frappe" "${APPS_TXT}"; then
    echo "a2frappe" >> "${APPS_TXT}"
  fi
fi
