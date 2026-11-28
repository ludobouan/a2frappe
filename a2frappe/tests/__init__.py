"""Test package helpers (including bench test-discovery fallback when pytest is absent)."""

from __future__ import annotations

try:
    import pytest
except ImportError:  # pragma: no cover - Frappe bench run-tests inside container without pytest

    class _PytestStub:
        @staticmethod
        def fixture(fn=None, **kwargs):
            return fn if fn is not None else (lambda f: f)

    pytest = _PytestStub()  # type: ignore[assignment]
