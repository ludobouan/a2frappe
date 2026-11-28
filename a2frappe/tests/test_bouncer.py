"""Standalone unit tests for schema_bouncer and a2ui_validator."""

from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from typing import Any

from a2frappe.tests import pytest

from a2frappe.a2frappe.bouncer import a2ui_validator, schema_bouncer


@dataclass
class FakeField:
    fieldname: str
    fieldtype: str = "Data"
    label: str = ""
    options: str | None = None
    reqd: int = 0
    read_only: int = 0
    permlevel: int = 0
    hidden: int = 0


class FakeMeta:
    def __init__(
        self,
        fields: list[FakeField],
        permitted_read: list[str],
        permitted_write: list[str] | None = None,
        permlevels_read: list[int] | None = None,
        permlevels_write: list[int] | None = None,
        title_field: str | None = None,
    ) -> None:
        self.fields = fields
        self._permitted_read = permitted_read
        self._permitted_write = permitted_write if permitted_write is not None else permitted_read
        self._permlevels_read = permlevels_read if permlevels_read is not None else [0]
        self._permlevels_write = permlevels_write if permlevels_write is not None else [0]
        self.title_field = title_field

    def get_permitted_fieldnames(self, permission_type: str = "read", user: str | None = None, parenttype: str | None = None) -> list[str]:
        if permission_type in ("write", "create"):
            return list(self._permitted_write)
        return list(self._permitted_read)

    def get_permlevel_access(self, permission_type: str = "read", user: str | None = None, parenttype: str | None = None) -> list[int]:
        if permission_type in ("write", "create"):
            return list(self._permlevels_write)
        return list(self._permlevels_read)


def _install_fake_frappe(
    monkeypatch: pytest.MonkeyPatch,
    perms: dict[tuple[str, str, str], bool],
    metas: dict[str, FakeMeta],
    lists: dict[str, list[dict[str, Any]]] | None = None,
    session_user: str = "alice@example.com",
) -> Any:
    fr = types.ModuleType("frappe")
    fr.session = types.SimpleNamespace(user=session_user)

    class _PermErr(PermissionError):
        pass

    fr.PermissionError = _PermErr

    def has_permission(doctype: str, ptype: str = "read", doc: Any = None, user: str | None = None) -> bool:
        u = user or fr.session.user
        return bool(perms.get((u, doctype, ptype), False))

    def get_meta(doctype: str) -> FakeMeta:
        return metas[doctype]

    def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
        rows = list((lists or {}).get(doctype, []))
        or_filters = kwargs.get("or_filters")
        if or_filters:
            needle = ""
            for cond in or_filters:
                if len(cond) >= 3 and cond[1] == "like":
                    needle = str(cond[2]).strip("%").lower()
                    break
            if needle:
                rows = [
                    r for r in rows
                    if any(needle in str(v).lower() for v in r.values() if v is not None)
                ]
        limit = kwargs.get("limit_page_length")
        if limit is not None:
            rows = rows[: int(limit)]
        return rows

    fr.has_permission = has_permission
    fr.get_meta = get_meta
    fr.get_list = get_list

    monkeypatch.setitem(sys.modules, "frappe", fr)
    monkeypatch.setattr(schema_bouncer, "frappe", fr)
    return fr


@pytest.fixture
def fake_frappe(monkeypatch: pytest.MonkeyPatch) -> Any:
    pi_meta = FakeMeta(
        fields=[
            FakeField("supplier", "Link", "Supplier", options="Supplier", permlevel=0),
            FakeField("bill_no", "Data", "Supplier Invoice No", permlevel=0),
            FakeField("grand_total", "Currency", "Grand Total", permlevel=0),
            FakeField("margin_secret", "Currency", "Internal Margin", permlevel=1),
            FakeField("items", "Table", "Items", options="Purchase Invoice Item", permlevel=0),
        ],
        permitted_read=["supplier", "bill_no", "grand_total", "items"],
        permitted_write=["supplier", "bill_no", "items"],
        permlevels_read=[0],
        permlevels_write=[0],
        title_field="supplier",
    )
    pii_meta = FakeMeta(
        fields=[
            FakeField("item_code", "Link", "Item", options="Item", permlevel=0),
            FakeField("qty", "Float", "Qty", permlevel=0),
            FakeField("rate", "Currency", "Rate", permlevel=0),
            FakeField("valuation_secret", "Currency", "Valuation Secret", permlevel=2),
        ],
        permitted_read=["item_code", "qty", "rate"],
        permitted_write=["item_code", "qty", "rate"],
        permlevels_read=[0],
    )
    supplier_meta = FakeMeta(
        fields=[FakeField("supplier_name", "Data", "Supplier Name")],
        permitted_read=["supplier_name"],
        title_field="supplier_name",
    )
    perms = {
        ("alice@example.com", "Purchase Invoice", "read"): True,
        ("alice@example.com", "Purchase Invoice", "write"): True,
        ("alice@example.com", "Purchase Invoice", "create"): True,
        ("alice@example.com", "Supplier", "read"): True,
        ("bob@example.com", "Purchase Invoice", "read"): True,
        ("bob@example.com", "Purchase Invoice", "write"): False,
        ("bob@example.com", "Supplier", "select"): True,
    }
    lists = {
        "Supplier": [
            {"name": "SUP-001", "supplier_name": "Apex Electronics Ltd"},
            {"name": "SUP-002", "supplier_name": "Beta Plastics Inc"},
        ]
    }
    return _install_fake_frappe(
        monkeypatch,
        perms=perms,
        metas={
            "Purchase Invoice": pi_meta,
            "Purchase Invoice Item": pii_meta,
            "Supplier": supplier_meta,
        },
        lists=lists,
    )


def test_schema_bouncer_filters_permlevel_and_child_table(fake_frappe: Any) -> None:
    schema = schema_bouncer.get_permitted_schema("Purchase Invoice", user="alice@example.com")
    assert schema["permitted"] is True
    assert "margin_secret" not in schema["permitted_fieldnames"]
    assert schema["permlevels"] == [0]

    filtered = schema_bouncer.filter_record_fields(
        "Purchase Invoice",
        {
            "name": "ACC-PINV-001",
            "supplier": "SUP-001",
            "grand_total": 500.0,
            "margin_secret": 99.0,
            "items": [
                {"item_code": "ITEM-1", "qty": 2, "rate": 250.0, "valuation_secret": 42.0}
            ],
        },
        user="alice@example.com",
    )
    assert filtered["name"] == "ACC-PINV-001"
    assert filtered["supplier"] == "SUP-001"
    assert "margin_secret" not in filtered
    assert filtered["items"] == [{"item_code": "ITEM-1", "qty": 2, "rate": 250.0}]


def test_schema_bouncer_rejects_unauthorized_doctype_and_guest(fake_frappe: Any) -> None:
    denied_schema = schema_bouncer.get_permitted_schema("Salary Slip", user="alice@example.com")
    assert denied_schema["permitted"] is False
    assert denied_schema["permitted_fieldnames"] == []

    with pytest.raises(PermissionError):
        schema_bouncer.filter_record_fields("Salary Slip", {"name": "SAL-1"}, user="alice@example.com")

    with pytest.raises(PermissionError):
        schema_bouncer.resolve_link_options("Salary Slip", user="Guest")


def test_resolve_link_options_supports_select_and_read(fake_frappe: Any) -> None:
    opts = schema_bouncer.resolve_link_options("Supplier", txt="Apex", user="alice@example.com")
    assert len(opts) == 1
    assert opts[0]["value"] == "SUP-001"
    assert opts[0]["label"] == "Apex Electronics Ltd"

    # Bob has select-only on Supplier
    bob_opts = schema_bouncer.resolve_link_options("Supplier", txt="SUP-002", user="bob@example.com")
    assert len(bob_opts) == 1
    assert bob_opts[0]["value"] == "SUP-002"


def test_a2ui_validator_rejects_unknown_component_and_xss_urls(fake_frappe: Any) -> None:
    bad_comp = a2ui_validator.build_surface_envelope(
        "s1",
        [{"id": "evil", "component": "ScriptTag", "html": "<script>alert(1)</script>"}],
        {},
    )
    with pytest.raises(a2ui_validator.A2UIValidationError, match="not in the A2UI allowlist"):
        a2ui_validator.validate_and_bounce_surface(bad_comp, user="alice@example.com")

    for bad_url in [
        "javascript:alert(1)",
        "  JaVaScRiPt:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
    ]:
        bad_url_surface = a2ui_validator.build_surface_envelope(
            "s2",
            [{"id": "img1", "component": "Image", "url": bad_url}],
            {},
        )
        with pytest.raises(a2ui_validator.A2UIValidationError, match="Unsafe"):
            a2ui_validator.validate_and_bounce_surface(bad_url_surface, user="alice@example.com")

    bad_call = a2ui_validator.build_surface_envelope(
        "s3",
        [
            {
                "id": "btn",
                "component": "Button",
                "action": {"@call": "openUrl", "args": {"url": "javascript:void(0)"}},
            }
        ],
        {},
    )
    with pytest.raises(a2ui_validator.A2UIValidationError):
        a2ui_validator.validate_and_bounce_surface(bad_call, user="alice@example.com")


def test_a2ui_validator_strips_unauthorized_fields_and_forces_readonly(fake_frappe: Any) -> None:
    envelope = a2ui_validator.build_surface_envelope(
        "inv-surface",
        [
            {
                "id": "root",
                "component": "Column",
                "children": ["f_sup", "f_secret", "inv_list"],
            },
            {
                "id": "f_sup",
                "component": "ErpField",
                "doctype": "Purchase Invoice",
                "fieldname": "supplier",
                "value": {"@path": "/header/supplier"},
                "readOnly": False,
            },
            {
                "id": "f_secret",
                "component": "ErpField",
                "doctype": "Purchase Invoice",
                "fieldname": "margin_secret",
                "value": {"@path": "/header/margin_secret"},
            },
            {
                "id": "inv_list",
                "component": "ErpRecordList",
                "doctype": "Purchase Invoice",
                "columns": [
                    {"fieldname": "name", "label": "ID"},
                    {"fieldname": "supplier", "label": "Supplier"},
                    {"fieldname": "margin_secret", "label": "Secret"},
                ],
                "rows": {"@path": "/rows"},
            },
        ],
        {
            "header": {"supplier": "SUP-001", "margin_secret": 999},
            "rows": [
                {"name": "PINV-1", "supplier": "SUP-001", "margin_secret": 999}
            ],
        },
    )

    # Bob has read-only on Purchase Invoice, and margin_secret is permlevel 1
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user="bob@example.com")
    assert bounced[0]["version"] == a2ui_validator.A2UI_VERSION == "1.0"

    comps = bounced[1]["updateComponents"]["components"]
    comp_ids = [c["id"] for c in comps]
    assert "f_secret" not in comp_ids
    assert "f_secret" not in comps[0]["children"]

    f_sup = next(c for c in comps if c["id"] == "f_sup")
    assert f_sup["readOnly"] is True

    inv_list = next(c for c in comps if c["id"] == "inv_list")
    col_names = [c["fieldname"] for c in inv_list["columns"]]
    assert col_names == ["name", "supplier"]

    data_rows = bounced[2]["updateDataModel"]["value"]["rows"]
    assert data_rows == [{"name": "PINV-1", "supplier": "SUP-001"}]


def test_a2ui_validator_rejects_unauthorized_doctype(fake_frappe: Any) -> None:
    envelope = a2ui_validator.build_surface_envelope(
        "payroll",
        [{"id": "list1", "component": "ErpRecordList", "doctype": "Salary Slip", "columns": ["name"], "rows": {"@path": "/rows"}}],
        {"rows": []},
    )
    with pytest.raises(PermissionError):
        a2ui_validator.validate_and_bounce_surface(envelope, user="alice@example.com")


def test_a2ui_validator_all_12_espresso_components_and_action_filtering(fake_frappe: Any) -> None:
    components = [
        {"id": "root", "component": "Column", "children": ["f1", "ct1", "rl1", "mr1", "ab1", "dv1", "kc1", "sb1", "ch1", "kb1", "tl1", "pp1"]},
        {"id": "f1", "component": "ErpField", "doctype": "Purchase Invoice", "fieldname": "supplier", "value": {"@path": "/supplier"}},
        {"id": "ct1", "component": "ErpChildTable", "parentDoctype": "Purchase Invoice", "childDoctype": "Purchase Invoice Item", "fieldname": "items", "columns": [{"fieldname": "item_code"}, {"fieldname": "valuation_secret"}], "rows": {"@path": "/items"}},
        {"id": "rl1", "component": "ErpRecordList", "doctype": "Purchase Invoice", "columns": ["name", "supplier"], "rows": {"@path": "/rows"}},
        {"id": "mr1", "component": "ErpMatchRow", "sourceLabel": "Vendor", "sourceValue": "Apex", "matchedDoctype": "Supplier", "matchedValue": {"@path": "/supplier"}},
        {
            "id": "ab1",
            "component": "ErpActionBar",
            "doctype": "Purchase Invoice",
            "actions": [
                {"label": "Save Draft", "actionName": "a2f_commit_action", "requiredPermission": "write"},
                {"label": "View", "actionName": "view", "requiredPermission": "read"},
            ],
        },
        {"id": "dv1", "component": "ErpDiffView", "title": "Diffs", "diffs": {"@path": "/diffs"}},
        {"id": "kc1", "component": "ErpKpiCard", "label": "Total", "value": {"@path": "/total"}},
        {"id": "sb1", "component": "ErpStatusBanner", "severity": "info", "title": "OK", "message": "Ready"},
        {"id": "ch1", "component": "ErpChart", "chartType": "bar", "title": "Spend", "series": {"@path": "/series"}, "labels": {"@path": "/labels"}},
        {"id": "kb1", "component": "ErpKanban", "doctype": "Purchase Invoice", "groupField": "supplier", "cards": {"@path": "/cards"}},
        {"id": "tl1", "component": "ErpTimeline", "events": {"@path": "/events"}},
        {"id": "pp1", "component": "ErpPrintPreview", "doctype": "Purchase Invoice", "docname": "NEW", "header": {"@path": "/header"}, "lines": {"@path": "/items"}, "totals": {"@path": "/totals"}},
    ]
    data_model = {
        "supplier": "SUP-001",
        "items": [{"item_code": "IT-1", "valuation_secret": 999}],
        "rows": [],
        "diffs": [],
        "total": 100,
        "series": [10],
        "labels": ["Nov"],
        "cards": [{"name": "PINV-1", "supplier": "SUP-001", "margin_secret": 88}],
        "events": [],
        "header": {"supplier": "SUP-001", "margin_secret": 88},
        "totals": {},
    }
    envelope = a2ui_validator.build_surface_envelope("all-12", components, data_model)
    # Bob lacks write on Purchase Invoice -> write action stripped, child table readOnly, secret fields stripped
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user="bob@example.com")
    out_comps = bounced[1]["updateComponents"]["components"]
    ct1 = next(c for c in out_comps if c["id"] == "ct1")
    assert ct1["readOnly"] is True
    assert [col["fieldname"] for col in ct1["columns"]] == ["item_code"]
    ab1 = next(c for c in out_comps if c["id"] == "ab1")
    assert [a["label"] for a in ab1["actions"]] == ["View"]
    out_dm = bounced[2]["updateDataModel"]["value"]
    assert out_dm["items"] == [{"item_code": "IT-1"}]
    assert out_dm["cards"] == [{"name": "PINV-1", "supplier": "SUP-001"}]
    assert out_dm["header"] == {"supplier": "SUP-001"}


def test_a2ui_validator_rejects_bad_version_catalog_path_and_duplicate_id(fake_frappe: Any) -> None:
    with pytest.raises(a2ui_validator.A2UIValidationError, match="Unsupported A2UI version"):
        a2ui_validator.validate_and_bounce_surface(
            [{"version": "0.9", "createSurface": {"surfaceId": "s", "catalogId": a2ui_validator.CATALOG_ERP_V1}}]
        )
    with pytest.raises(a2ui_validator.A2UIValidationError, match="Unsupported catalogId"):
        a2ui_validator.validate_and_bounce_surface(
            [{"version": a2ui_validator.A2UI_VERSION, "createSurface": {"surfaceId": "s", "catalogId": "https://evil.test/cat.json"}}]
        )
    with pytest.raises(a2ui_validator.A2UIValidationError, match="Path traversal"):
        a2ui_validator.validate_and_bounce_surface(
            a2ui_validator.build_surface_envelope("s", [{"id": "t", "component": "Text", "text": {"@path": "/a/../b"}}], {})
        )
    with pytest.raises(a2ui_validator.A2UIValidationError, match="Duplicate component id"):
        a2ui_validator.validate_and_bounce_surface(
            a2ui_validator.build_surface_envelope(
                "s",
                [{"id": "dup", "component": "Text", "text": "a"}, {"id": "dup", "component": "Text", "text": "b"}],
                {},
            )
        )


def test_schema_bouncer_rejects_empty_permlevels_even_if_has_permission_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_meta = FakeMeta(
        fields=[FakeField("email", "Data", "Email", permlevel=0)],
        permitted_read=["email"],
        permlevels_read=[],
    )
    _install_fake_frappe(
        monkeypatch,
        perms={("restricted@example.com", "User", "read"): True},
        metas={"User": user_meta},
    )
    schema = schema_bouncer.get_permitted_schema("User", user="restricted@example.com", ptype="read")
    assert schema["permitted"] is False
    assert schema["permlevels"] == []
    assert schema["permitted_fieldnames"] == []

