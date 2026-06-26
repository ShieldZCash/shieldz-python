import hashlib
import hmac
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from shieldz import (
    Shieldz,
    ShieldzError,
    SignatureVerificationError,
    construct_event,
    verify_signature,
)

INVOICE = {
    "id": "inv_1",
    "object": "invoice",
    "amount_usd_cents": 5000,
    "status": "pending",
    "settlement": {"chain": "BASE", "asset": "USDC", "address": "0xabc"},
    "pay_url": "https://shieldz.cash/pay/inv_1",
    "mode": "test",
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silence
        pass

    def _send(self, code, obj, headers=None):
        self.send_response(code)
        self.send_header("content-type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def _body(self):
        n = int(self.headers.get("content-length", 0))
        return json.loads(self.rfile.read(n)) if n else None

    def do_GET(self):
        self.server.requests.append(("GET", self.path))
        if self.path.startswith("/invoices/inv_1"):
            return self._send(200, INVOICE)
        if self.path.startswith("/invoices/missing"):
            return self._send(404, {"error": {"type": "invalid_request", "code": "invoice_not_found", "message": "no"}}, {"cf-ray": "ray9-IST"})
        if self.path.startswith("/invoices"):
            after = ""
            if "starting_after=" in self.path:
                after = self.path.split("starting_after=")[1].split("&")[0]
            if after == "inv_2":
                return self._send(200, {"object": "list", "data": [dict(INVOICE, id="inv_3")], "has_more": False})
            return self._send(200, {"object": "list", "data": [dict(INVOICE, id="inv_1"), dict(INVOICE, id="inv_2")], "has_more": True})
        self._send(404, {"error": {"code": "not_found", "type": "invalid_request", "message": "no"}})

    def do_POST(self):
        body = self._body()
        self.server.requests.append(("POST", self.path, body))
        n = len([r for r in self.server.requests if r[0] == "POST"])
        if self.path == "/invoices":
            if body.get("amount_usd_cents", 0) < 100:
                return self._send(400, {"error": {"type": "invalid_request", "code": "invalid_amount", "message": "too small", "param": "amount_usd_cents"}})
            if self.server.fail_first and n == 1:
                return self._send(503, {"error": {"type": "api_error", "code": "unavailable", "message": "retry"}})
            return self._send(201, dict(INVOICE, amount_usd_cents=body["amount_usd_cents"], idempotency_key=body.get("idempotency_key")))
        self._send(404, {"error": {"code": "not_found", "type": "invalid_request", "message": "no"}})


class MockServer:
    def __init__(self, fail_first=False):
        self.httpd = HTTPServer(("localhost", 0), Handler)
        self.httpd.requests = []
        self.httpd.fail_first = fail_first
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        self.url = f"http://localhost:{self.httpd.server_address[1]}"
        self.requests = self.httpd.requests
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()


class TestClient(unittest.TestCase):
    def test_requires_api_key(self):
        with self.assertRaises(ValueError):
            Shieldz("")

    def test_create_retrieve_list(self):
        with MockServer() as m:
            s = Shieldz("sk_test", base_url=m.url, max_retry_delay=0.01)
            inv = s.invoices.create(amount_usd_cents=5000, memo="x")
            self.assertEqual(inv["id"], "inv_1")
            self.assertTrue(m.requests[-1][2]["idempotency_key"].startswith("auto_"))
            got = s.invoices.retrieve("inv_1")
            self.assertEqual(got["id"], "inv_1")
            page = s.invoices.list(limit=2)
            self.assertEqual(page["object"], "list")

    def test_error_envelope(self):
        with MockServer() as m:
            s = Shieldz("sk_test", base_url=m.url, max_retries=0)
            with self.assertRaises(ShieldzError) as cm:
                s.invoices.create(amount_usd_cents=1)
            self.assertEqual(cm.exception.status, 400)
            self.assertEqual(cm.exception.code, "invalid_amount")
            self.assertEqual(cm.exception.param, "amount_usd_cents")

    def test_404_request_id(self):
        with MockServer() as m:
            s = Shieldz("sk_test", base_url=m.url, max_retries=0)
            with self.assertRaises(ShieldzError) as cm:
                s.invoices.retrieve("missing")
            self.assertEqual(cm.exception.status, 404)
            self.assertEqual(cm.exception.request_id, "ray9-IST")

    def test_retry_then_succeed_idempotent(self):
        with MockServer(fail_first=True) as m:
            s = Shieldz("sk_test", base_url=m.url, max_retry_delay=0.01)
            inv = s.invoices.create(amount_usd_cents=5000)
            self.assertEqual(inv["amount_usd_cents"], 5000)
            keys = [r[2]["idempotency_key"] for r in m.requests if r[0] == "POST"]
            self.assertEqual(len(keys), 2)
            self.assertEqual(keys[0], keys[1])

    def test_list_all_paginates(self):
        with MockServer() as m:
            s = Shieldz("sk_test", base_url=m.url, max_retry_delay=0.01)
            ids = [i["id"] for i in s.invoices.list_all(limit=2)]
            self.assertEqual(ids, ["inv_1", "inv_2", "inv_3"])


SECRET = "whsec_test"


def sign(body, secret=SECRET, t=None):
    t = t if t is not None else int(time.time())
    h = hmac.new(secret.encode(), f"{t}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"t={t},v1={h}"


class TestWebhooks(unittest.TestCase):
    body = json.dumps({"type": "invoice.paid", "id": "inv_1"})

    def test_valid(self):
        self.assertTrue(verify_signature(self.body, sign(self.body), SECRET))
        ev = construct_event(self.body, sign(self.body), SECRET)
        self.assertEqual(ev["type"], "invoice.paid")

    def test_bytes_body(self):
        self.assertTrue(verify_signature(self.body.encode(), sign(self.body), SECRET))

    def test_rotation_multiple_v1(self):
        t = int(time.time())
        good = sign(self.body, t=t).split("v1=")[1]
        header = f"t={t},v1={'0'*64},v1={good}"
        self.assertTrue(verify_signature(self.body, header, SECRET))

    def test_tampered(self):
        with self.assertRaises(SignatureVerificationError):
            verify_signature(self.body + " ", sign(self.body), SECRET)

    def test_wrong_secret(self):
        with self.assertRaises(SignatureVerificationError):
            verify_signature(self.body, sign(self.body), "whsec_other")

    def test_stale(self):
        old = int(time.time()) - 3600
        with self.assertRaises(SignatureVerificationError):
            verify_signature(self.body, sign(self.body, t=old), SECRET)

    def test_custom_now_tolerance(self):
        t = 1_000_000
        self.assertTrue(verify_signature(self.body, sign(self.body, t=t), SECRET, now=t + 10, tolerance=60))

    def test_malformed(self):
        for h in ["", "garbage", "v1=abc"]:
            with self.assertRaises(SignatureVerificationError):
                verify_signature(self.body, h, SECRET)


if __name__ == "__main__":
    unittest.main()
