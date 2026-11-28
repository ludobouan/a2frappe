"""Pytest configuration and live HTTP/Docker helpers for a2frappe integration tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
COMPOSE_FILE = REPO_ROOT / "docker" / "compose.yaml"

BASE_URL = os.environ.get("A2FRAPPE_BASE_URL", "http://localhost:8080").rstrip("/")
MCP_URL = os.environ.get("A2FRAPPE_MCP_URL", f"{BASE_URL}/mcp")
SITE_NAME = os.environ.get("A2FRAPPE_SITE_NAME", "a2f.localhost")
RUN_INTEGRATION = os.environ.get("A2FRAPPE_RUN_INTEGRATION") == "1"
REQUIRE_LIVE = os.environ.get("A2FRAPPE_REQUIRE_LIVE") == "1"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "integration: live Streamable HTTP and workflow E2E tests against Docker ERPNext v16",
    )


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    text: str
    json_data: Any


def _lower_headers(headers: Any) -> dict[str, str]:
    return {k.lower(): v for k, v in dict(headers).items()}


def http_request(
    method: str,
    url: str,
    json_body: Any | None = None,
    token: str | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> HttpResponse:
    req_headers: dict[str, str] = {"Accept": "application/json, text/event-stream"}
    if headers:
        req_headers.update(headers)
    if token:
        req_headers["Authorization"] = f"Bearer {token}"

    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url=url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                parsed = None
            return HttpResponse(
                status=resp.status,
                headers=_lower_headers(resp.headers),
                text=raw,
                json_data=parsed,
            )
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = None
        return HttpResponse(
            status=err.code,
            headers=_lower_headers(err.headers),
            text=raw,
            json_data=parsed,
        )


def rpc_call(
    method: str,
    params: dict[str, Any] | None = None,
    rpc_id: int | str = 1,
    token: str | None = None,
    session_id: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> HttpResponse:
    headers = dict(extra_headers or {})
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    payload: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "method": method,
    }
    if params is not None:
        payload["params"] = params
    return http_request("POST", MCP_URL, json_body=payload, token=token, headers=headers)


def extract_tool_result(resp: HttpResponse) -> dict[str, Any]:
    assert resp.status == 200, f"Expected HTTP 200, got {resp.status}: {resp.text}"
    assert isinstance(resp.json_data, dict), f"Expected JSON dict, got: {resp.text}"
    assert "message" not in resp.json_data, "Unexpected Frappe {'message': ...} wrapper"
    assert resp.json_data.get("jsonrpc") == "2.0"
    if "error" in resp.json_data:
        raise AssertionError(f"Unexpected JSON-RPC error: {resp.json_data['error']}")
    return resp.json_data["result"]


def extract_write_gate_token(obj: Any) -> str | None:
    """Recursively locate a writeGateToken inside A2UI structuredContent."""
    if isinstance(obj, dict):
        if isinstance(obj.get("writeGateToken"), str) and obj["writeGateToken"]:
            return obj["writeGateToken"]
        if isinstance(obj.get("write_gate_token"), str) and obj["write_gate_token"]:
            return obj["write_gate_token"]
        for val in obj.values():
            found = extract_write_gate_token(val)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = extract_write_gate_token(item)
            if found:
                return found
    return None


def is_live_stack_reachable() -> bool:
    try:
        resp = http_request("GET", f"{BASE_URL}/api/method/ping", timeout=2.5)
        return resp.status == 200
    except OSError:
        return False


def _detect_compose_cmd() -> list[str] | None:
    if shutil.which("docker"):
        probe = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            return ["docker", "compose"]
    if shutil.which("docker-compose"):
        return ["docker-compose"]
    return None


def _fetch_token_from_docker(user: str) -> str:
    compose = _detect_compose_cmd()
    if not compose:
        raise RuntimeError("Neither 'docker compose' nor 'docker-compose' is available")
    kwargs = json.dumps({"user": user})
    cmd = [
        *compose,
        "-f",
        str(COMPOSE_FILE),
        "exec",
        "-T",
        "backend",
        "bench",
        "--site",
        SITE_NAME,
        "execute",
        "a2frappe.a2frappe.demo.seed.ensure_test_bearer_token",
        "--kwargs",
        kwargs,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    return data["access_token"]


@pytest.fixture(scope="session")
def live_server() -> str:
    if not RUN_INTEGRATION and not REQUIRE_LIVE:
        pytest.skip("Set A2FRAPPE_RUN_INTEGRATION=1 to run live Docker MCP integration tests.")
    if not is_live_stack_reachable():
        msg = f"Live ERPNext stack is unreachable at {BASE_URL}. Start via docker/scripts/bootstrap.sh up."
        if REQUIRE_LIVE:
            pytest.fail(msg)
        pytest.skip(msg)
    return MCP_URL


@pytest.fixture(scope="session")
def bearer_token(live_server: str) -> str:
    env_token = os.environ.get("A2FRAPPE_BEARER_TOKEN")
    if env_token:
        return env_token
    return _fetch_token_from_docker("a2f.tester@a2f.localhost")


@pytest.fixture(scope="session")
def restricted_bearer_token(live_server: str) -> str:
    env_token = os.environ.get("A2FRAPPE_RESTRICTED_BEARER_TOKEN")
    if env_token:
        return env_token
    return _fetch_token_from_docker("a2f.restricted@a2f.localhost")
