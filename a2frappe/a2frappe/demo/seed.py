"""Idempotent ERPNext v16 fixture seeder and OAuth test token helpers for a2frappe."""

from __future__ import annotations

import secrets
from typing import Any

DEMO_COMPANY = "A2Frappe Demo Corp"
DEMO_COMPANY_ABBR = "A2F"
DEMO_CURRENCY = "USD"
DEMO_SUPPLIER = "Apex Electronics Ltd"
DEMO_BOM_PREFERRED_NAME = "BOM-FG-Widget-A-001"

DEMO_ITEMS = (
    {
        "item_code": "FG-Widget-A",
        "item_name": "Widget A Finished Good",
        "item_group": "Products",
        "valuation_rate": 50.0,
    },
    {
        "item_code": "RM-Aluminum-Plate",
        "item_name": "Aluminum Plate",
        "item_group": "Raw Material",
        "valuation_rate": 12.0,
    },
    {
        "item_code": "RM-M3-Screw",
        "item_name": "M3 Screw",
        "item_group": "Raw Material",
        "valuation_rate": 0.5,
    },
)

DEMO_WAREHOUSE_LABELS = ("Stores", "Work In Progress", "Finished Goods")
DEMO_OAUTH_APP_NAME = "A2Frappe Integration Test"
TESTER_USER = "a2f.tester@a2f.localhost"
RESTRICTED_USER = "a2f.restricted@a2f.localhost"


def _get_frappe():
    import frappe

    return frappe


def _ensure_erpnext_setup_fixtures(frappe: Any) -> None:
    """Install ERPNext preset fixtures (Warehouse Types, Stock Entry Types, etc.) on fresh sites."""
    try:
        from erpnext.setup.setup_wizard.operations import install_fixtures
    except ImportError:
        return

    if not frappe.db.exists("Warehouse Type", "Transit") or not frappe.db.exists(
        "Stock Entry Type", "Manufacture"
    ):
        install_fixtures.install("United States")


def _ensure_erpnext_defaults(frappe: Any, company: str) -> None:
    """Ensure Price Lists, Global Defaults, and Stock Settings are initialized on fresh sites."""
    try:
        from erpnext.setup.setup_wizard.operations import install_fixtures
    except ImportError:
        return

    if not frappe.db.exists("Price List", "Standard Buying"):
        args = frappe._dict(
            {
                "currency": DEMO_CURRENCY,
                "company_name": company,
                "country": "United States",
            }
        )
        install_fixtures.install_defaults(args)


def _ensure_company(frappe: Any) -> str:
    if frappe.db.exists("Company", DEMO_COMPANY):
        return DEMO_COMPANY

    doc = frappe.get_doc(
        {
            "doctype": "Company",
            "company_name": DEMO_COMPANY,
            "abbr": DEMO_COMPANY_ABBR,
            "default_currency": DEMO_CURRENCY,
            "country": "United States",
            "enable_perpetual_inventory": 1,
            "create_chart_of_accounts_based_on": "Standard Template",
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def _ensure_fiscal_year(frappe: Any, company: str) -> str:
    today = str(frappe.utils.nowdate())
    year = today[:4]
    year_start = f"{year}-01-01"
    year_end = f"{year}-12-31"

    existing = frappe.get_all(
        "Fiscal Year",
        filters={"year_start_date": ["<=", today], "year_end_date": [">=", today]},
        pluck="name",
        limit=1,
    )
    if existing:
        fy = frappe.get_doc("Fiscal Year", existing[0])
        companies = [
            row["company"] if isinstance(row, dict) else getattr(row, "company", None)
            for row in (getattr(fy, "companies", None) or [])
        ]
        if company not in companies:
            fy.append("companies", {"company": company})
            fy.save(ignore_permissions=True)
        return fy.name

    fy = frappe.get_doc(
        {
            "doctype": "Fiscal Year",
            "year": year,
            "year_start_date": year_start,
            "year_end_date": year_end,
            "companies": [{"company": company}],
        }
    )
    fy.insert(ignore_permissions=True)
    return fy.name


def _ensure_warehouse(frappe: Any, label: str, company: str) -> str:
    expected_name = f"{label} - {DEMO_COMPANY_ABBR}"
    if frappe.db.exists("Warehouse", expected_name):
        return expected_name

    by_label = frappe.db.get_value(
        "Warehouse",
        {"warehouse_name": label, "company": company},
        "name",
    )
    if by_label:
        return by_label

    parent_wh = f"All Warehouses - {DEMO_COMPANY_ABBR}"
    payload: dict[str, Any] = {
        "doctype": "Warehouse",
        "warehouse_name": label,
        "company": company,
        "is_group": 0,
    }
    if frappe.db.exists("Warehouse", parent_wh):
        payload["parent_warehouse"] = parent_wh

    doc = frappe.get_doc(payload)
    doc.insert(ignore_permissions=True)
    return doc.name


def _ensure_supplier(frappe: Any) -> str:
    existing = frappe.db.get_value(
        "Supplier",
        {"supplier_name": DEMO_SUPPLIER},
        "name",
    )
    if existing:
        return existing
    if frappe.db.exists("Supplier", DEMO_SUPPLIER):
        return DEMO_SUPPLIER

    supplier_group = None
    for candidate in ("Raw Material", "Hardware", "All Supplier Groups"):
        if frappe.db.exists("Supplier Group", candidate):
            supplier_group = candidate
            break
    if not supplier_group:
        groups = frappe.get_all("Supplier Group", pluck="name", limit=1)
        if groups:
            supplier_group = groups[0]
        else:
            sg = frappe.get_doc(
                {
                    "doctype": "Supplier Group",
                    "supplier_group_name": "Raw Material",
                }
            )
            sg.insert(ignore_permissions=True)
            supplier_group = sg.name

    doc = frappe.get_doc(
        {
            "doctype": "Supplier",
            "supplier_name": DEMO_SUPPLIER,
            "supplier_group": supplier_group,
            "supplier_type": "Company",
            "default_currency": DEMO_CURRENCY,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def _ensure_uom(frappe: Any, uom_name: str = "Nos") -> str:
    if frappe.db.exists("UOM", uom_name):
        return uom_name
    doc = frappe.get_doc({"doctype": "UOM", "uom_name": uom_name})
    doc.insert(ignore_permissions=True)
    return doc.name


def _ensure_item_group(frappe: Any, preferred: str) -> str:
    for candidate in (preferred, "All Item Groups"):
        if frappe.db.exists("Item Group", candidate):
            return candidate
    groups = frappe.get_all("Item Group", pluck="name", limit=1)
    if groups:
        return groups[0]
    doc = frappe.get_doc({"doctype": "Item Group", "item_group_name": preferred})
    doc.insert(ignore_permissions=True)
    return doc.name


def _ensure_items(frappe: Any) -> list[str]:
    uom = _ensure_uom(frappe, "Nos")
    codes: list[str] = []
    for spec in DEMO_ITEMS:
        code = spec["item_code"]
        if not frappe.db.exists("Item", code):
            item_group = _ensure_item_group(frappe, spec["item_group"])
            doc = frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": code,
                    "item_name": spec["item_name"],
                    "item_group": item_group,
                    "stock_uom": uom,
                    "is_stock_item": 1,
                    "include_item_in_manufacturing": 1,
                    "valuation_rate": spec["valuation_rate"],
                    "standard_rate": spec["valuation_rate"],
                }
            )
            doc.insert(ignore_permissions=True)
        codes.append(code)
    return codes


def _ensure_bom(frappe: Any, company: str) -> str:
    if frappe.db.exists("BOM", DEMO_BOM_PREFERRED_NAME):
        return DEMO_BOM_PREFERRED_NAME

    existing = frappe.get_all(
        "BOM",
        filters={
            "item": "FG-Widget-A",
            "company": company,
            "docstatus": 1,
            "is_active": 1,
        },
        pluck="name",
        limit=1,
    )
    if existing:
        return existing[0]

    doc = frappe.get_doc(
        {
            "doctype": "BOM",
            "item": "FG-Widget-A",
            "company": company,
            "quantity": 1,
            "is_active": 1,
            "is_default": 1,
            "currency": DEMO_CURRENCY,
            "rm_cost_as_per": "Valuation Rate",
            "items": [
                {
                    "item_code": "RM-Aluminum-Plate",
                    "qty": 2,
                    "uom": "Nos",
                    "rate": 12.0,
                },
                {
                    "item_code": "RM-M3-Screw",
                    "qty": 8,
                    "uom": "Nos",
                    "rate": 0.5,
                },
            ],
        }
    )
    doc.insert(ignore_permissions=True)
    doc.submit()
    return doc.name


def _ensure_stock_balances(frappe: Any, company: str, stores_wh: str) -> str | None:
    targets = {
        "RM-Aluminum-Plate": (200.0, 12.0),
        "RM-M3-Screw": (1000.0, 0.5),
    }
    receipt_items: list[dict[str, Any]] = []
    for item_code, (min_qty, rate) in targets.items():
        actual_qty = float(
            frappe.db.get_value(
                "Bin",
                {"item_code": item_code, "warehouse": stores_wh},
                "actual_qty",
            )
            or 0.0
        )
        deficit = min_qty - actual_qty
        if deficit > 0:
            receipt_items.append(
                {
                    "item_code": item_code,
                    "qty": deficit,
                    "t_warehouse": stores_wh,
                    "basic_rate": rate,
                    "allow_zero_valuation_rate": 0,
                }
            )

    if not receipt_items:
        return None

    se = frappe.get_doc(
        {
            "doctype": "Stock Entry",
            "stock_entry_type": "Material Receipt",
            "purpose": "Material Receipt",
            "company": company,
            "to_warehouse": stores_wh,
            "items": receipt_items,
        }
    )
    se.insert(ignore_permissions=True)
    se.submit()
    return se.name


def _ensure_purchase_order(frappe: Any, company: str, supplier: str, stores_wh: str) -> str:
    existing = frappe.get_all(
        "Purchase Order",
        filters={
            "supplier": supplier,
            "company": company,
            "docstatus": 1,
            "status": ["not in", ["Closed", "Completed", "Cancelled"]],
        },
        pluck="name",
        limit=1,
    )
    if existing:
        return existing[0]

    schedule_date = frappe.utils.add_days(frappe.utils.nowdate(), 7)
    po = frappe.get_doc(
        {
            "doctype": "Purchase Order",
            "supplier": supplier,
            "company": company,
            "currency": DEMO_CURRENCY,
            "schedule_date": schedule_date,
            "set_warehouse": stores_wh,
            "items": [
                {
                    "item_code": "RM-Aluminum-Plate",
                    "qty": 100,
                    "rate": 12.0,
                    "warehouse": stores_wh,
                    "schedule_date": schedule_date,
                },
                {
                    "item_code": "RM-M3-Screw",
                    "qty": 500,
                    "rate": 0.5,
                    "warehouse": stores_wh,
                    "schedule_date": schedule_date,
                },
            ],
        }
    )
    po.insert(ignore_permissions=True)
    po.submit()
    return po.name


def _ensure_work_order_in_process(
    frappe: Any,
    company: str,
    bom_no: str,
    stores_wh: str,
    wip_wh: str,
    fg_wh: str,
) -> str:
    existing = frappe.get_all(
        "Work Order",
        filters={
            "production_item": "FG-Widget-A",
            "company": company,
            "docstatus": 1,
            "status": "In Process",
        },
        pluck="name",
        limit=1,
    )
    if existing:
        return existing[0]

    not_started = frappe.get_all(
        "Work Order",
        filters={
            "production_item": "FG-Widget-A",
            "company": company,
            "docstatus": 1,
            "status": "Not Started",
        },
        pluck="name",
        limit=1,
    )
    if not_started:
        wo = frappe.get_doc("Work Order", not_started[0])
    else:
        wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "production_item": "FG-Widget-A",
                "bom_no": bom_no,
                "qty": 50,
                "company": company,
                "source_warehouse": stores_wh,
                "wip_warehouse": wip_wh,
                "fg_warehouse": fg_wh,
                "planned_start_date": frappe.utils.now_datetime(),
            }
        )
        wo.insert(ignore_permissions=True)
        wo.submit()

    # Transfer materials to WIP so Work Order transitions to "In Process"
    posting_time = (
        frappe.utils.nowtime()
        if hasattr(frappe.utils, "nowtime")
        else str(frappe.utils.now_datetime()).split(" ")[-1][:8]
    )
    se = frappe.get_doc(
        {
            "doctype": "Stock Entry",
            "stock_entry_type": "Material Transfer for Manufacture",
            "purpose": "Material Transfer for Manufacture",
            "work_order": wo.name,
            "company": company,
            "posting_date": frappe.utils.nowdate(),
            "posting_time": posting_time,
            "from_bom": 1,
            "bom_no": bom_no,
            "fg_completed_qty": wo.qty,
            "from_warehouse": stores_wh,
            "to_warehouse": wip_wh,
        }
    )
    if hasattr(se, "get_items"):
        se.get_items()
    if not getattr(se, "items", None):
        se.append(
            "items",
            {
                "item_code": "RM-Aluminum-Plate",
                "qty": 100,
                "s_warehouse": stores_wh,
                "t_warehouse": wip_wh,
            },
        )
        se.append(
            "items",
            {
                "item_code": "RM-M3-Screw",
                "qty": 400,
                "s_warehouse": stores_wh,
                "t_warehouse": wip_wh,
            },
        )
    se.insert(ignore_permissions=True)
    se.submit()
    return wo.name


def _ensure_user(frappe: Any, email: str, first_name: str, roles: list[str]) -> str:
    if frappe.db.exists("User", email):
        user_doc = frappe.get_doc("User", email)
        current_roles = {row.role for row in (getattr(user_doc, "roles", None) or [])}
        target_roles = set(roles)
        if current_roles != target_roles:
            user_doc.set("roles", [{"role": role} for role in roles])
            user_doc.save(ignore_permissions=True)
        return user_doc.name

    user_doc = frappe.get_doc(
        {
            "doctype": "User",
            "email": email,
            "first_name": first_name,
            "enabled": 1,
            "user_type": "System User",
            "send_welcome_email": 0,
            "roles": [{"role": role} for role in roles],
        }
    )
    user_doc.insert(ignore_permissions=True)
    return user_doc.name


def _ensure_oauth_client(frappe: Any, app_name: str = DEMO_OAUTH_APP_NAME) -> str:
    existing = frappe.db.get_value("OAuth Client", {"app_name": app_name}, "name")
    if existing:
        return existing

    doc = frappe.get_doc(
        {
            "doctype": "OAuth Client",
            "app_name": app_name,
            "redirect_uris": "http://localhost:8080/callback",
            "default_redirect_uri": "http://localhost:8080/callback",
            "grant_type": "Authorization Code",
            "response_type": "Code",
            "scopes": "all openid",
            "skip_authorization": 1,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def ensure_test_bearer_token(
    user: str = TESTER_USER,
    client_id: str | None = None,
    expires_in: int = 86400,
) -> dict[str, Any]:
    """Idempotently find or mint an active OAuth Bearer Token for integration tests."""
    frappe = _get_frappe()
    if not frappe.db.exists("User", user):
        if user == RESTRICTED_USER:
            _ensure_user(frappe, RESTRICTED_USER, "Restricted", ["Stock User", "Purchase User"])
        elif user == TESTER_USER:
            _ensure_user(
                frappe,
                TESTER_USER,
                "Tester",
                ["System Manager", "Stock Manager", "Purchase Manager", "Manufacturing User", "Accounts User"],
            )

    resolved_client = client_id or _ensure_oauth_client(frappe)
    now_dt = frappe.utils.now_datetime()
    existing = frappe.get_all(
        "OAuth Bearer Token",
        filters={
            "user": user,
            "client": resolved_client,
            "status": "Active",
            "expiration_time": [">", now_dt],
        },
        fields=["name", "access_token", "expiration_time"],
        order_by="expiration_time desc",
        limit=1,
    )
    if existing:
        row = existing[0]
        return {
            "user": user,
            "client": resolved_client,
            "access_token": row["access_token"],
            "expiration_time": str(row["expiration_time"]),
        }

    access_token = secrets.token_urlsafe(32)
    refresh_token = secrets.token_urlsafe(32)
    expiration_time = frappe.utils.add_to_date(now_dt, seconds=int(expires_in))
    token_doc = frappe.get_doc(
        {
            "doctype": "OAuth Bearer Token",
            "client": resolved_client,
            "user": user,
            "scopes": "all openid",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": int(expires_in),
            "expiration_time": expiration_time,
            "status": "Active",
        }
    )
    token_doc.insert(ignore_permissions=True)
    frappe.db.commit()
    return {
        "user": user,
        "client": resolved_client,
        "access_token": access_token,
        "expiration_time": str(expiration_time),
    }


def seed_demo() -> dict[str, Any]:
    """Idempotently seed all ERPNext v16 fixtures and test OAuth clients/tokens."""
    frappe = _get_frappe()

    _ensure_erpnext_setup_fixtures(frappe)
    company = _ensure_company(frappe)
    _ensure_erpnext_defaults(frappe, company)
    fiscal_year = _ensure_fiscal_year(frappe, company)
    warehouses = {
        label: _ensure_warehouse(frappe, label, company) for label in DEMO_WAREHOUSE_LABELS
    }
    supplier = _ensure_supplier(frappe)
    items = _ensure_items(frappe)
    bom = _ensure_bom(frappe, company)
    stock_entry = _ensure_stock_balances(frappe, company, warehouses["Stores"])
    purchase_order = _ensure_purchase_order(frappe, company, supplier, warehouses["Stores"])
    work_order = _ensure_work_order_in_process(
        frappe,
        company,
        bom,
        warehouses["Stores"],
        warehouses["Work In Progress"],
        warehouses["Finished Goods"],
    )

    tester_user = _ensure_user(
        frappe,
        TESTER_USER,
        "A2Frappe Tester",
        ["System Manager", "Stock Manager", "Purchase Manager", "Manufacturing User", "Accounts User"],
    )
    restricted_user = _ensure_user(
        frappe,
        RESTRICTED_USER,
        "A2Frappe Restricted",
        ["Stock User", "Purchase User"],
    )
    oauth_client = _ensure_oauth_client(frappe)
    tester_token = ensure_test_bearer_token(user=tester_user, client_id=oauth_client)
    restricted_token = ensure_test_bearer_token(user=restricted_user, client_id=oauth_client)

    frappe.db.commit()

    return {
        "company": company,
        "fiscal_year": fiscal_year,
        "warehouses": warehouses,
        "supplier": supplier,
        "items": items,
        "bom": bom,
        "initial_receipt_stock_entry": stock_entry,
        "purchase_order": purchase_order,
        "work_order": work_order,
        "users": {
            "tester": tester_user,
            "restricted": restricted_user,
        },
        "oauth_client": oauth_client,
        "tokens": {
            "tester": tester_token["access_token"],
            "restricted": restricted_token["access_token"],
        },
    }
