"""Offline contract, syntax, compose, and mocked-Frappe seeder tests."""

from __future__ import annotations

import os
import py_compile
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

from a2frappe.a2frappe.demo import seed

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_DIR = REPO_ROOT / "docker"


class _FakeDoc:
    def __init__(self, data: dict[str, Any]):
        self._data = dict(data)
        self.doctype = data["doctype"]
        self.name = data.get("name") or _default_name(data)
        self.docstatus = 0

    def __getattr__(self, item: str) -> Any:
        if item.startswith("_"):
            raise AttributeError(item)
        return self._data.get(item)

    def append(self, tablefield: str, row: dict[str, Any]) -> None:
        self._data.setdefault(tablefield, [])
        self._data[tablefield].append(types.SimpleNamespace(**row))

    def set(self, field: str, value: Any) -> None:
        if field == "roles" and isinstance(value, list):
            self._data[field] = [types.SimpleNamespace(**r) for r in value]
        else:
            self._data[field] = value

    def get_items(self) -> None:
        self._data.setdefault(
            "items",
            [
                {
                    "item_code": "RM-Aluminum-Plate",
                    "qty": 100,
                    "s_warehouse": self._data.get("from_warehouse"),
                    "t_warehouse": self._data.get("to_warehouse"),
                }
            ],
        )

    def insert(self, ignore_permissions: bool = False) -> "_FakeDoc":
        self._store[self.doctype][self.name] = self
        return self

    def save(self, ignore_permissions: bool = False) -> "_FakeDoc":
        self._store[self.doctype][self.name] = self
        return self

    def submit(self) -> "_FakeDoc":
        self.docstatus = 1
        if self.doctype == "Work Order":
            self._data["status"] = "Not Started"
        elif self.doctype == "Stock Entry" and self._data.get("purpose") == "Material Transfer for Manufacture":
            wo_name = self._data.get("work_order")
            if wo_name and wo_name in self._store["Work Order"]:
                self._store["Work Order"][wo_name]._data["status"] = "In Process"
        elif self.doctype == "Stock Entry" and self._data.get("purpose") == "Material Receipt":
            for item in self._data.get("items", []):
                key = f"{item['item_code']}::{item['t_warehouse']}"
                self._store["Bin"][key] = _FakeDoc(
                    {
                        "doctype": "Bin",
                        "name": key,
                        "item_code": item["item_code"],
                        "warehouse": item["t_warehouse"],
                        "actual_qty": float(item["qty"]),
                    }
                )
        self._store[self.doctype][self.name] = self
        return self


def _default_name(data: dict[str, Any]) -> str:
    dt = data["doctype"]
    if dt == "Company":
        return data["company_name"]
    if dt == "Fiscal Year":
        return data["year"]
    if dt == "Warehouse":
        return f"{data['warehouse_name']} - {seed.DEMO_COMPANY_ABBR}"
    if dt == "Supplier":
        return data["supplier_name"]
    if dt == "Item":
        return data["item_code"]
    if dt == "UOM":
        return data["uom_name"]
    if dt == "Item Group":
        return data["item_group_name"]
    if dt == "Supplier Group":
        return data["supplier_group_name"]
    if dt == "BOM":
        return seed.DEMO_BOM_PREFERRED_NAME
    if dt == "User":
        return data["email"]
    if dt == "OAuth Client":
        return "oauth-client-001"
    if dt == "OAuth Bearer Token":
        return f"token-{data['user']}"
    return f"{dt.replace(' ', '-').upper()}-001"


def _build_fake_frappe() -> tuple[Any, dict[str, dict[str, _FakeDoc]]]:
    from collections import defaultdict

    store: dict[str, dict[str, _FakeDoc]] = defaultdict(dict)
    _FakeDoc._store = store  # type: ignore[attr-defined]

    class _FakeDB:
        def __init__(self) -> None:
            self.commits = 0

        def exists(self, doctype: str, name: str) -> bool:
            return name in store[doctype]

        def get_value(self, doctype: str, filters: Any, fieldname: str) -> Any:
            if isinstance(filters, str):
                doc = store[doctype].get(filters)
                return getattr(doc, fieldname, None) if doc else None
            for doc in store[doctype].values():
                if all(getattr(doc, k, None) == v for k, v in filters.items()):
                    return getattr(doc, fieldname, None)
            return None

        def commit(self) -> None:
            self.commits += 1

    def _matches(doc: _FakeDoc, filters: dict[str, Any]) -> bool:
        for key, val in filters.items():
            actual = getattr(doc, key, None)
            if isinstance(val, list) and len(val) == 2:
                op, target = val
                if op == "not in" and actual in target:
                    return False
                if op == "<=" and str(actual) > str(target):
                    return False
                if op == ">=" and str(actual) < str(target):
                    return False
                if op == ">" and str(actual) <= str(target):
                    return False
            elif actual != val:
                return False
        return True

    fake = types.SimpleNamespace()
    fake.db = _FakeDB()
    fake.utils = types.SimpleNamespace(
        nowdate=lambda: "2026-11-28",
        now_datetime=lambda: "2026-11-28 23:00:00",
        add_days=lambda d, n: f"2026-12-{n:02d}",
        add_to_date=lambda dt, seconds=0: "2099-01-01 00:00:00",
    )

    def get_doc(arg1: Any, arg2: str | None = None) -> _FakeDoc:
        if isinstance(arg1, dict):
            doc = _FakeDoc(arg1)
            if arg1["doctype"] == "User":
                doc.set("roles", arg1.get("roles", []))
            return doc
        return store[arg1][arg2]  # type: ignore[index]

    def get_all(
        doctype: str,
        filters: dict[str, Any] | None = None,
        fields: list[str] | None = None,
        pluck: str | None = None,
        order_by: str | None = None,
        limit: int | None = None,
    ) -> list[Any]:
        docs = [d for d in store[doctype].values() if _matches(d, filters or {})]
        if limit:
            docs = docs[:limit]
        if pluck:
            return [getattr(d, pluck) for d in docs]
        if fields:
            return [{f: getattr(d, f, None) for f in fields} for d in docs]
        return [d.name for d in docs]

    fake.get_doc = get_doc
    fake.get_all = get_all
    return fake, store


def test_python_files_compile_cleanly() -> None:
    targets = [
        REPO_ROOT / "a2frappe" / "a2frappe" / "demo" / "__init__.py",
        REPO_ROOT / "a2frappe" / "a2frappe" / "demo" / "seed.py",
        REPO_ROOT / "tests" / "integration" / "__init__.py",
        REPO_ROOT / "tests" / "integration" / "conftest.py",
        REPO_ROOT / "tests" / "integration" / "test_mcp_http.py",
        REPO_ROOT / "tests" / "integration" / "test_workflows_e2e.py",
    ]
    for path in targets:
        assert path.exists(), f"Missing expected file: {path}"
        py_compile.compile(str(path), doraise=True)


def test_shell_scripts_executable_and_valid_syntax() -> None:
    scripts = [
        DOCKER_DIR / "scripts" / "bootstrap.sh",
        DOCKER_DIR / "scripts" / "init-site.sh",
        DOCKER_DIR / "scripts" / "install-editable.sh",
    ]
    for script in scripts:
        assert script.exists(), f"Missing script: {script}"
        assert os.access(script, os.X_OK), f"Script is not executable: {script}"
        res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"bash -n failed for {script}: {res.stderr}"


def test_docker_compose_yaml_valid_and_complete() -> None:
    compose_path = DOCKER_DIR / "compose.yaml"
    env_example_path = DOCKER_DIR / ".env.example"
    readme_path = DOCKER_DIR / "README.md"
    assert compose_path.exists()
    assert env_example_path.exists()
    assert readme_path.exists()

    raw = compose_path.read_text(encoding="utf-8")
    init_site_raw = (DOCKER_DIR / "scripts" / "init-site.sh").read_text(encoding="utf-8")
    for expected in (
        "mariadb:10.11",
        "redis:7-alpine",
        "frappe/erpnext:",
        "a2f.localhost",
        ":8080",
        "init-site.sh",
        "/home/frappe/frappe-bench/apps/a2frappe",
    ):
        assert expected in raw, f"Expected {expected!r} in compose.yaml"
    assert "a2frappe.a2frappe.demo.seed.seed_demo" in init_site_raw

    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(raw)
        services = set(parsed.get("services", {}).keys())
        required_services = {
            "db",
            "redis-cache",
            "redis-queue",
            "configurator",
            "create-site",
            "backend",
            "frontend",
        }
        assert required_services.issubset(services), f"Missing services: {required_services - services}"
    except ImportError:
        for svc in ("db:", "redis-cache:", "redis-queue:", "configurator:", "create-site:", "backend:", "frontend:"):
            assert svc in raw


def test_seed_demo_idempotency_with_mocked_frappe(monkeypatch: Any) -> None:
    fake_frappe, store = _build_fake_frappe()
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    first = seed.seed_demo()
    assert first["company"] == seed.DEMO_COMPANY
    assert first["supplier"] == seed.DEMO_SUPPLIER
    assert first["bom"] == seed.DEMO_BOM_PREFERRED_NAME
    assert set(first["items"]) == {"FG-Widget-A", "RM-Aluminum-Plate", "RM-M3-Screw"}
    assert len(store["Purchase Order"]) == 1
    assert len(store["Work Order"]) == 1
    assert store["Work Order"][first["work_order"]].status == "In Process"
    assert len(store["OAuth Client"]) == 1
    assert len(store["OAuth Bearer Token"]) == 2

    stock_entries_after_first = len(store["Stock Entry"])
    tokens_after_first = dict(first["tokens"])

    second = seed.seed_demo()
    assert second["company"] == first["company"]
    assert second["purchase_order"] == first["purchase_order"]
    assert second["work_order"] == first["work_order"]
    assert len(store["Purchase Order"]) == 1
    assert len(store["Work Order"]) == 1
    assert len(store["Stock Entry"]) == stock_entries_after_first
    assert len(store["OAuth Client"]) == 1
    assert len(store["OAuth Bearer Token"]) == 2
    assert second["tokens"] == tokens_after_first


def test_ensure_test_bearer_token_reuses_active_token(monkeypatch: Any) -> None:
    fake_frappe, store = _build_fake_frappe()
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    t1 = seed.ensure_test_bearer_token(user=seed.RESTRICTED_USER)
    t2 = seed.ensure_test_bearer_token(user=seed.RESTRICTED_USER)
    assert t1["access_token"] == t2["access_token"]
    assert t1["user"] == seed.RESTRICTED_USER
    assert len(store["OAuth Bearer Token"]) == 1
