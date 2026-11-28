"""MCP Apps (SEP-1865) UI resource serving for ui://a2frappe/surface.html."""

from __future__ import annotations

import copy
import os
import sys
from pathlib import Path
from typing import Any

try:
    import frappe
except ImportError:  # pragma: no cover - standalone test fallback
    frappe = None  # type: ignore[assignment]


RESOURCE_URI = "ui://a2frappe/surface.html"
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"
MAX_RESOURCE_BYTES = 10 * 1024 * 1024  # 10 MiB SEP-1865 hard limit

RESOURCE_META: dict[str, Any] = {
    "ui": {
        "prefersBorder": False,
        "csp": {
            "connectDomains": [],
            "resourceDomains": [],
            "frameDomains": [],
            "baseUriDomains": [],
        },
    }
}

PLACEHOLDER_SURFACE_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>A2Frappe MCP App</title>
    <style>
      body {
        margin: 0;
        padding: 24px;
        background: var(--color-background-primary, #ffffff);
        color: var(--color-text-primary, #1f272e);
        font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
      }
      .a2f-placeholder {
        border: 1px solid var(--color-border-primary, #e2e6e9);
        border-radius: 8px;
        padding: 16px 20px;
        background: var(--color-background-secondary, #f8f9fa);
      }
      code {
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 0.9em;
      }
    </style>
  </head>
  <body>
    <div class="a2f-placeholder" role="status">
      <strong>A2Frappe UI bundle not built yet.</strong>
      <p>
        Expected single-file MCP App bundle at
        <code>a2frappe/public/mcp_app/surface.html</code>.
        Build it with <code>cd frontend &amp;&amp; npm run build</code>, or set
        <code>A2FRAPPE_APP_HTML</code> / site config <code>a2frappe_dev_surface_html</code>.
      </p>
    </div>
  </body>
</html>
"""


class ResourceNotFoundError(LookupError):
    """Raised when a requested MCP resource URI does not exist."""


def _get_frappe():
    return frappe if frappe is not None else sys.modules.get("frappe")


def _default_surface_html_path() -> Path:
    return Path(__file__).resolve().parents[2] / "public" / "mcp_app" / "surface.html"


def resolve_surface_html_path() -> Path:
    """Resolve the HTML bundle path from env, site config, or default app public dir."""
    env_path = os.environ.get("A2FRAPPE_APP_HTML", "").strip()
    if env_path:
        return Path(env_path).expanduser()

    frappe_mod = _get_frappe()
    if frappe_mod is not None:
        conf = getattr(frappe_mod, "conf", None)
        if conf is not None:
            dev_path = conf.get("a2frappe_dev_surface_html") if hasattr(conf, "get") else None
            if isinstance(dev_path, str) and dev_path.strip():
                return Path(dev_path.strip()).expanduser()

    return _default_surface_html_path()


def load_surface_html() -> str:
    """Load the single-file MCP App HTML bundle or return a clean placeholder if unbuilt."""
    path = resolve_surface_html_path()
    if path.is_file():
        raw = path.read_bytes()
        if raw.strip():
            if len(raw) > MAX_RESOURCE_BYTES:
                raise ValueError(
                    f"MCP App resource {path} exceeds 10 MiB limit ({len(raw)} bytes)"
                )
            return raw.decode("utf-8")
    return PLACEHOLDER_SURFACE_HTML


def list_resources() -> list[dict[str, Any]]:
    """Return MCP resource descriptors exposed by A2Frappe."""
    return [
        {
            "uri": RESOURCE_URI,
            "name": "A2Frappe Surface",
            "title": "A2Frappe ERPNext Surface",
            "description": "Frappe Espresso A2UI v1.0 interactive MCP App surface",
            "mimeType": RESOURCE_MIME_TYPE,
            "_meta": copy.deepcopy(RESOURCE_META),
        }
    ]


def read_resource(uri: str) -> dict[str, Any]:
    """Return MCP ReadResourceResult for ``ui://a2frappe/surface.html``."""
    if uri != RESOURCE_URI:
        raise ResourceNotFoundError(f"Unknown resource URI: {uri}")

    html = load_surface_html()
    return {
        "contents": [
            {
                "uri": RESOURCE_URI,
                "mimeType": RESOURCE_MIME_TYPE,
                "text": html,
                "_meta": copy.deepcopy(RESOURCE_META),
            }
        ]
    }
