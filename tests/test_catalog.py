import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from shieldz import Shieldz

KINDS = {"products": "product", "prices": "price", "payment_links": "payment_link", "invoices": "invoice"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, method):
        n = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(n)) if n else None
        url = urlparse(self.path)
        self.server.requests.append((method, url.path, parse_qs(url.query), body))
        kind = url.path.split("/")[1]
        obj = KINDS[kind]
        if method == "GET" and url.path == "/" + kind:
            out, code = {"object": "list", "data": [{"object": obj}]}, 200
        else:
            out, code = {"id": obj + "_1", "object": obj, **(body or {})}, 201 if method == "POST" and url.path == "/" + kind else 200
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._reply("GET")

    def do_POST(self):
        self._reply("POST")


class CatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.server.requests = []
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.client = Shieldz("sk_test_x", base_url=f"http://127.0.0.1:{cls.server.server_port}")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.server.requests.clear()

    def test_products(self):
        p = self.client.products.create(name="Blue hoodie", default_price_data={"unit_amount_usd_cents": 4999})
        self.assertEqual(p["object"], "product")
        method, path, _, body = self.server.requests[0]
        self.assertEqual((method, path), ("POST", "/products"))
        self.assertEqual(body["default_price_data"], {"unit_amount_usd_cents": 4999})
        self.assertTrue(body["idempotency_key"].startswith("auto_"))

        self.client.products.update("prod_1", active=False)
        self.client.products.list(active=True)
        self.assertEqual(self.server.requests[1][:2], ("POST", "/products/prod_1"))
        self.assertEqual(self.server.requests[1][3]["active"], False)
        self.assertEqual(self.server.requests[2][:3], ("GET", "/products", {"active": ["true"]}))

    def test_prices_and_links(self):
        self.client.prices.create(product="prod_1", unit_amount_usd_cents=8999)
        self.client.prices.list(product="prod_1")
        self.client.prices.retrieve("price_1")
        self.client.payment_links.create(line_items=[{"product": "prod_1", "quantity": 1}], collect_shipping_address=True)
        self.client.payment_links.retrieve("plink/../x")
        r = self.server.requests
        self.assertEqual(r[0][:2], ("POST", "/prices"))
        self.assertEqual(r[1][:3], ("GET", "/prices", {"product": ["prod_1"]}))
        self.assertEqual(r[2][:2], ("GET", "/prices/price_1"))
        self.assertEqual(r[3][3]["line_items"], [{"product": "prod_1", "quantity": 1}])
        # IDs are escaped into the path.
        self.assertEqual(r[4][1], "/payment_links/plink%2F..%2Fx")

    def test_line_item_invoice(self):
        self.client.invoices.create(
            line_items=[{"price": "price_1", "quantity": 2}, {"price_data": {"name": "Gift wrap", "unit_amount_usd_cents": 300}}],
            client_reference_id="A-1043",
        )
        body = self.server.requests[0][3]
        self.assertEqual(len(body["line_items"]), 2)
        self.assertEqual(body["client_reference_id"], "A-1043")


if __name__ == "__main__":
    unittest.main()
