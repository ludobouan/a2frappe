"""Standalone unit tests for strict Write Gate token minting & atomic consumption."""

from __future__ import annotations

import pickle
import sys
import time
import types
from dataclasses import dataclass
from typing import Any

from a2frappe.tests import pytest

from a2frappe.a2frappe.bouncer import schema_bouncer, write_gate


@dataclass
class _Field:
    fieldname: str
    fieldtype: str = "Data"
    label: str = ""
    options: str | None = None
    permlevel: int = 0


class _Meta:
    def __init__(self, fields: list[_Field], permitted: list[str]) -> None:
        self.fields = fields
        self._permitted = permitted

    def get_permitted_fieldnames(self, permission_type: str = "read", user: str | None = None, parenttype: str | None = None) -> list[str]:
        return list(self._permitted)

    def get_permlevel_access(self, permission_type: str = "read", user: str | None = None, parenttype: str | None = None) -> list[int]:
        return [0]


class _FakeRedisCache:
    """Simulates Frappe RedisWrapper with make_key + getdel / Lua eval."""

    def __init__(self, use_getdel: bool = True) -> None:
        self._store: dict[str, bytes] = {}
        self.use_getdel = use_getdel

    def make_key(self, key: str) -> str:
        return f"site1|{key}"

    def set_value(self, key: str, val: Any, expires_in_sec: int = 600) -> None:
        self._store[self.make_key(key)] = pickle.dumps(val)

    def get_value(self, key: str) -> Any:
        raw = self._store.get(self.make_key(key))
        return pickle.loads(raw) if raw is not None else None

    def delete_value(self, key: str) -> None:
        self._store.pop(self.make_key(key), None)

    def getdel(self, full_key: str) -> bytes | None:
        if not self.use_getdel:
            raise AttributeError("simulated Redis < 6.2 without GETDEL")
        return self._store.pop(full_key, None)

    def eval(self, script: str, numkeys: int, full_key: str) -> bytes | None:
        return self._store.pop(full_key, None)


class _FakeDoc:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = dict(data)
        self.name = data.get("name") or "ACC-PINV-2026-0001"
        self.docstatus = 0
        self.inserted = False
        self.submitted = False
        self.saved = False

    def insert(self, ignore_permissions: bool = False) -> None:
        self.inserted = True

    def submit(self) -> None:
        self.submitted = True
        self.docstatus = 1

    def update(self, values: dict[str, Any]) -> None:
        self.data.update(values)

    def save(self) -> None:
        self.saved = True


@pytest.fixture
def wg_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    write_gate.reset_memory_store()
    fr = types.ModuleType("frappe")
    fr.session = types.SimpleNamespace(user="alice@example.com")
    fr.PermissionError = type("PermissionError", (PermissionError,), {})

    cache = _FakeRedisCache(use_getdel=True)
    created_docs: list[_FakeDoc] = []
    settings = {
        "write_gate_ttl_seconds": 600,
        "allow_direct_draft_creation": 0,
        "audit_logging_enabled": 1,
    }
    perms = {
        ("alice@example.com", "Purchase Invoice", "read"): True,
        ("alice@example.com", "Purchase Invoice", "create"): True,
        ("alice@example.com", "Purchase Invoice", "write"): True,
        ("alice@example.com", "Purchase Invoice", "submit"): False,
        ("bob@example.com", "Purchase Invoice", "read"): True,
        ("bob@example.com", "Purchase Invoice", "create"): False,
    }
    metas = {
        "Purchase Invoice": _Meta(
            fields=[
                _Field("supplier", "Link", options="Supplier"),
                _Field("bill_no", "Data"),
                _Field("grand_total", "Currency"),
                _Field("items", "Table", options="Purchase Invoice Item"),
            ],
            permitted=["supplier", "bill_no", "grand_total", "items"],
        ),
        "Purchase Invoice Item": _Meta(
            fields=[_Field("item_code"), _Field("qty", "Float"), _Field("rate", "Currency")],
            permitted=["item_code", "qty", "rate"],
        ),
    }

    fr.cache = cache
    fr.db = types.SimpleNamespace(
        get_single_value=lambda dt, fn: settings.get(fn)
    )
    fr.has_permission = lambda dt, ptype="read", doc=None, user=None: bool(
        perms.get((user or fr.session.user, dt, ptype), False)
    )
    fr.get_meta = lambda dt: metas[dt]

    def get_doc(arg1: Any, arg2: Any = None) -> _FakeDoc:
        if isinstance(arg1, dict):
            doc = _FakeDoc(arg1)
            if arg1.get("doctype") != "A2Frappe Audit Log":
                created_docs.append(doc)
            return doc
        return _FakeDoc({"doctype": arg1, "name": arg2})

    fr.get_doc = get_doc

    monkeypatch.setitem(sys.modules, "frappe", fr)
    monkeypatch.setattr(schema_bouncer, "frappe", fr)
    monkeypatch.setattr(write_gate, "frappe", fr)
    return {"fr": fr, "cache": cache, "docs": created_docs, "settings": settings, "perms": perms}


def test_mint_peek_and_single_use_consume(wg_env: dict[str, Any]) -> None:
    minted = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_draft",
        doc_payload={"supplier": "SUP-001", "bill_no": "INV-99", "items": [{"item_code": "IT-1", "qty": 2, "rate": 10}]},
    )
    assert minted["token"]
    assert minted["payload_hash"]

    peeked = write_gate.peek_token(minted["token"])
    assert peeked is not None
    assert peeked["user"] == "alice@example.com"

    res = write_gate.consume_and_commit(
        token=minted["token"],
        user="alice@example.com",
        overrides={"bill_no": "INV-99-REV"},
    )
    assert res["ok"] is True
    assert res["docname"] == "ACC-PINV-2026-0001"
    assert res["docstatus"] == 0
    assert wg_env["docs"][0].inserted is True
    assert wg_env["docs"][0].data["bill_no"] == "INV-99-REV"

    # Second replay MUST fail atomically
    with pytest.raises(write_gate.WriteGateError, match="invalid, already consumed"):
        write_gate.consume_and_commit(token=minted["token"], user="alice@example.com")


def test_cross_user_token_replay_rejected(wg_env: dict[str, Any]) -> None:
    minted = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_draft",
        doc_payload={"supplier": "SUP-001", "bill_no": "INV-100"},
    )
    with pytest.raises(PermissionError, match="belongs to 'alice@example.com'"):
        write_gate.consume_and_commit(token=minted["token"], user="bob@example.com")


def test_expired_token_rejected(wg_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    minted = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_draft",
        doc_payload={"supplier": "SUP-001"},
        ttl_seconds=5,
    )
    future = time.time() + 10
    monkeypatch.setattr(write_gate.time, "time", lambda: future)
    assert write_gate.peek_token(minted["token"]) is None
    with pytest.raises(write_gate.WriteGateError, match="expired"):
        write_gate.consume_and_commit(token=minted["token"], user="alice@example.com")


def test_lua_fallback_and_protected_override_rejected(wg_env: dict[str, Any]) -> None:
    wg_env["cache"].use_getdel = False
    minted = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_draft",
        doc_payload={"supplier": "SUP-001"},
    )
    with pytest.raises(PermissionError, match="Protected field 'docstatus'"):
        write_gate.consume_and_commit(
            token=minted["token"],
            user="alice@example.com",
            overrides={"docstatus": 1},
        )


def test_memory_fallback_when_no_frappe_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    write_gate.reset_memory_store()
    monkeypatch.setattr(write_gate, "frappe", None)
    monkeypatch.delitem(sys.modules, "frappe", raising=False)

    minted = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_draft",
        doc_payload={"supplier": "SUP-001"},
    )
    assert write_gate.peek_token(minted["token"]) is not None
    # Guest cannot mint
    with pytest.raises(PermissionError):
        write_gate.mint_token("Guest", "Purchase Invoice", "create_draft", {})


def test_direct_draft_creation_setting_check(wg_env: dict[str, Any]) -> None:
    assert write_gate.can_direct_draft_create("Purchase Invoice", user="alice@example.com") is False
    wg_env["settings"]["allow_direct_draft_creation"] = 1
    assert write_gate.can_direct_draft_create("Purchase Invoice", user="alice@example.com") is True
    assert write_gate.can_direct_draft_create("Purchase Invoice", user="bob@example.com") is False


def test_submit_requires_submit_permission_and_update_works(wg_env: dict[str, Any]) -> None:
    minted = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_submitted",
        doc_payload={"supplier": "SUP-001"},
    )
    # Alice lacks submit permission
    with pytest.raises(PermissionError, match="'submit' permission"):
        write_gate.consume_and_commit(token=minted["token"], user="alice@example.com")

    wg_env["perms"][("alice@example.com", "Purchase Invoice", "submit")] = True
    minted2 = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="create_submitted",
        doc_payload={"supplier": "SUP-001"},
    )
    res = write_gate.consume_and_commit(token=minted2["token"], user="alice@example.com")
    assert res["docstatus"] == 1
    assert wg_env["docs"][-1].submitted is True

    minted_upd = write_gate.mint_token(
        user="alice@example.com",
        doctype="Purchase Invoice",
        operation="update",
        docname="ACC-PINV-2026-0001",
        doc_payload={"bill_no": "UPDATED-01"},
    )
    upd_res = write_gate.consume_and_commit(
        token=minted_upd["token"],
        user="alice@example.com",
        overrides={"items": [{"item_code": "IT-1", "qty": 3, "rate": 20, "docstatus": 1}]},
    )
    assert upd_res["ok"] is True
    assert upd_res["docname"] == "ACC-PINV-2026-0001"

