from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Iterator, Optional

from .errors import ShieldzError

VERSION = "0.2.0"
DEFAULT_BASE_URL = "https://shieldz.cash/api/v1"
_RETRYABLE = {429, 500, 502, 503, 504}


class Shieldz:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 2,
        max_retry_delay: float = 8.0,
    ):
        if not api_key:
            raise ValueError("Shieldz: api_key is required")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.max_retry_delay = max_retry_delay
        self.invoices = Invoices(self)
        self.products = CatalogResource(self, "/products")
        self.prices = CatalogResource(self, "/prices")
        self.payment_links = CatalogResource(self, "/payment_links")

    def _backoff(self, attempt: int) -> float:
        base = min(self.max_retry_delay, 0.5 * (2 ** attempt))
        return base * (0.5 + random.random() * 0.5)

    def request(self, method: str, path: str, *, query: Optional[dict] = None, body: Optional[dict] = None) -> Any:
        url = self.base_url + path
        if query:
            params = {k: v for k, v in query.items() if v is not None}
            if params:
                url += "?" + urllib.parse.urlencode(params)

        if (
            method == "POST"
            and self.max_retries > 0
            and isinstance(body, dict)
            and not body.get("idempotency_key")
        ):
            body = {**body, "idempotency_key": "auto_" + uuid.uuid4().hex}

        data = json.dumps(body).encode() if body is not None else None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": f"shieldz-python/{VERSION}",
        }

        attempt = 0
        while True:
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    text = resp.read().decode()
                    return json.loads(text) if text else {}
            except urllib.error.HTTPError as e:
                if e.code in _RETRYABLE and attempt < self.max_retries:
                    time.sleep(self._retry_after(e) or self._backoff(attempt))
                    attempt += 1
                    continue
                request_id = e.headers.get("x-request-id") or e.headers.get("cf-ray")
                payload: Any = {}
                try:
                    payload = json.loads(e.read().decode())
                except Exception:
                    pass
                env = payload.get("error", {}) if isinstance(payload, dict) else {}
                raise ShieldzError(e.code, env, request_id) from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt < self.max_retries:
                    time.sleep(self._backoff(attempt))
                    attempt += 1
                    continue
                raise ShieldzError(0, {"type": "connection_error", "code": "network_error", "message": str(e)}) from None

    @staticmethod
    def _retry_after(e: urllib.error.HTTPError) -> Optional[float]:
        value = e.headers.get("retry-after")
        if not value:
            return None
        try:
            return float(value)
        except ValueError:
            return None


class Invoices:
    def __init__(self, client: Shieldz):
        self._client = client

    def create(self, **params: Any) -> Any:
        return self._client.request("POST", "/invoices", body=params)

    def retrieve(self, invoice_id: str) -> Any:
        return self._client.request("GET", f"/invoices/{urllib.parse.quote(invoice_id, safe='')}")

    def list(self, **params: Any) -> Any:
        return self._client.request(
            "GET",
            "/invoices",
            query={
                "limit": params.get("limit"),
                "starting_after": params.get("starting_after"),
                "status": params.get("status"),
            },
        )

    def list_all(self, **params: Any) -> Iterator[Any]:
        """Iterate every invoice, following the cursor across pages."""
        starting_after = params.get("starting_after")
        while True:
            page = self.list(
                limit=params.get("limit"),
                status=params.get("status"),
                starting_after=starting_after,
            )
            data = page.get("data", [])
            for invoice in data:
                yield invoice
            if not page.get("has_more") or not data:
                return
            starting_after = data[-1]["id"]


class CatalogResource:
    """Products, prices and payment links: the catalog a buy button or payment
    link sells from, so a buyer's browser never sets the price."""

    def __init__(self, client: Shieldz, path: str):
        self._client = client
        self._path = path

    def create(self, **params: Any) -> Any:
        return self._client.request("POST", self._path, body=params)

    def retrieve(self, object_id: str) -> Any:
        return self._client.request("GET", f"{self._path}/{urllib.parse.quote(object_id, safe='')}")

    def update(self, object_id: str, **params: Any) -> Any:
        """Products: default_price_data adds a new price. Prices: only active=."""
        return self._client.request("POST", f"{self._path}/{urllib.parse.quote(object_id, safe='')}", body=params)

    def list(self, **params: Any) -> Any:
        """Products take active=, prices product=."""
        query = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in params.items()}
        return self._client.request("GET", self._path, query=query)
