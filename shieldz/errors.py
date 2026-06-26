from __future__ import annotations

from typing import Any, Optional


class ShieldzError(Exception):
    """Raised for any non-2xx response (status 0 for connection/timeout errors)."""

    def __init__(self, status: int, body: Optional[dict] = None, request_id: Optional[str] = None):
        body = body or {}
        super().__init__(body.get("message") or f"Shieldz API error (HTTP {status})")
        self.status = status
        self.type = body.get("type", "api_error")
        self.code = body.get("code", "unknown")
        self.param = body.get("param")
        self.request_id = request_id
