"""Frappe bench run-tests integration suite for a2frappe inside ERPNext v16."""

from __future__ import annotations

import unittest

try:
    import frappe
    from frappe.tests import IntegrationTestCase
except ImportError:  # pragma: no cover - standalone host pytest without Frappe
    frappe = None  # type: ignore[assignment]
    IntegrationTestCase = None  # type: ignore[assignment,misc]

if IntegrationTestCase is not None:
    from a2frappe.a2frappe.bouncer import schema_bouncer, write_gate
    from a2frappe.a2frappe.doctype.a2frappe_settings.a2frappe_settings import (
        get_a2frappe_settings,
    )
    from a2frappe.a2frappe.mcp.transport import McpEndpointRenderer

    class TestA2FrappeBenchIntegration(IntegrationTestCase):
        """Verify DocTypes, MCP renderer, schema bouncer, and Redis write gate in Frappe."""

        def test_settings_and_renderer(self) -> None:
            settings = get_a2frappe_settings()
            self.assertEqual(settings["enabled"], 1)
            self.assertGreater(settings["write_gate_ttl_seconds"], 0)
            self.assertTrue(McpEndpointRenderer("/mcp").can_render())
            self.assertFalse(McpEndpointRenderer("/api/method/ping").can_render())

        def test_schema_bouncer_blocks_restricted_user_on_user_doctype(self) -> None:
            if not frappe.db.exists("User", "a2f.restricted@a2f.localhost"):
                self.skipTest("Demo restricted user not seeded")
            schema = schema_bouncer.get_permitted_schema(
                "User", user="a2f.restricted@a2f.localhost", ptype="read"
            )
            self.assertFalse(schema["permitted"])
            self.assertEqual(schema["permlevels"], [])

        def test_write_gate_redis_mint_and_single_use_consume(self) -> None:
            if not frappe.db.exists("User", "a2f.tester@a2f.localhost"):
                self.skipTest("Demo tester user not seeded")
            minted = write_gate.mint_token(
                user="a2f.tester@a2f.localhost",
                doctype="ToDo",
                operation="create_draft",
                doc_payload={"description": "Bench test write-gate item"},
            )
            token = minted["token"]
            self.assertIsNotNone(write_gate.peek_token(token))
            res = write_gate.consume_and_commit(
                token=token, user="a2f.tester@a2f.localhost", overrides={}
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["doctype"], "ToDo")
            self.assertIsNone(write_gate.peek_token(token))
            with self.assertRaises(write_gate.WriteGateError):
                write_gate.consume_and_commit(
                    token=token, user="a2f.tester@a2f.localhost", overrides={}
                )
