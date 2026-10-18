# shieldz

[![CI](https://github.com/ShieldZCash/shieldz-python/actions/workflows/ci.yml/badge.svg)](https://github.com/ShieldZCash/shieldz-python/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/shieldz.svg)](https://pypi.org/project/shieldz/)
[![Python](https://img.shields.io/pypi/pyversions/shieldz.svg)](https://pypi.org/project/shieldz/)

Official Python SDK for [**Shieldz**](https://shieldz.cash) — non-custodial crypto payments with **$0 fees**.

Accept **USDC/USDT** across Base, Arbitrum, Optimism, Polygon, and Ethereum, plus native **Bitcoin** and shielded **Zcash**. Funds settle straight to your own wallet — Shieldz never holds them, and never asks for your keys.

- 🪪 **Non-custodial** — payments go wallet → wallet; you keep the keys.
- 🌐 **Zero dependencies** — pure Python standard library (`urllib`, `hmac`, `hashlib`).
- 🔁 **Resilient** — automatic retries with backoff, idempotent invoice creation, and cursor auto-pagination.

## Install

```bash
pip install shieldz
```

Requires Python 3.8+.

## Quickstart

```python
import os
from shieldz import Shieldz

shieldz = Shieldz(os.environ["SHIELDZ_API_KEY"])

invoice = shieldz.invoices.create(
    amount_usd_cents=5000,           # $50.00
    memo="Order #1234",
    metadata={"order_id": "1234"},
)
print(invoice["id"], invoice["status"], invoice["pay_url"])
# → send your customer to invoice["pay_url"] (the hosted checkout)
```

### Retrieve, list & auto-paginate

```python
inv = shieldz.invoices.retrieve("Qgvz8WQw0mnv2M8")

page = shieldz.invoices.list(limit=20, status="paid")

for invoice in shieldz.invoices.list_all(status="paid"):
    print(invoice["id"])
```

### Idempotency

Retryable POSTs get an auto `idempotency_key` so a retried create can't duplicate. Pass your own to tie it to your order:

```python
shieldz.invoices.create(amount_usd_cents=5000, idempotency_key="order_1234")
```

## Products, prices & payment links

Sell from a catalog, the way Stripe does: prices live in Shieldz, so a buyer's
browser can never change what they pay.

```python
hoodie = shieldz.products.create(
    name="Blue hoodie",
    default_price_data={"unit_amount_usd_cents": 4999},
)

# A hosted page (link["url"]) and the target of the widget's buy button:
#   <button data-shieldz-link="plink_…">Buy now</button>
link = shieldz.payment_links.create(
    line_items=[{"product": hoodie["id"], "adjustable_quantity": {"enabled": True, "maximum": 5}}],
    collect_shipping_address=True,
)

# Or price an order on your server:
invoice = shieldz.invoices.create(
    line_items=[
        {"price": hoodie["default_price"]["id"], "quantity": 2},
        {"price_data": {"name": "Gift wrap", "unit_amount_usd_cents": 300}},
    ],
    client_reference_id="A-1043",
)
```

Paid invoices carry `line_items`, `payment_link`, `client_reference_id` and,
when the link asked for it, `shipping`.

Products and payment links have no test mode: a link takes real payments
whichever key made it. To try a priced checkout without real money, create an
invoice with `line_items` and an `sk_test_` key. A checkout's total must be
from $1 to $100,000. The full walkthrough is in
[`examples/catalog.py`](examples/catalog.py).

## Webhooks

Register an HTTPS endpoint in the dashboard and save the `whsec_…` signing secret. **Verify against the raw request body** (e.g. Flask):

```python
from flask import Flask, request
from shieldz import construct_event, SignatureVerificationError

app = Flask(__name__)

@app.post("/webhooks/shieldz")
def webhook():
    try:
        event = construct_event(
            request.get_data(),                      # raw bytes
            request.headers.get("X-Shieldz-Signature", ""),
            os.environ["SHIELDZ_WEBHOOK_SECRET"],
        )
    except SignatureVerificationError:
        return "", 400
    if event["type"] == "invoice.paid":
        ...  # fulfill — dedupe on X-Shieldz-Delivery (at-least-once)
    return "", 200
```

`verify_signature(raw_body, header, secret)` is also exported if you just want a bool. During the 24h after a secret rotation the header carries both signatures and either matches.

## Errors

```python
from shieldz import ShieldzError

try:
    shieldz.invoices.create(amount_usd_cents=1)
except ShieldzError as e:
    print(e.status, e.type, e.code, e.param, e.request_id)
```

## Configuration

```python
Shieldz(
    api_key="sk_live_…",
    base_url="https://shieldz.cash/api/v1",  # default
    timeout=30.0,                             # seconds
    max_retries=2,                            # 0 disables
    max_retry_delay=8.0,
)
```

## Links

- API reference (pdoc): https://shieldzcash.github.io/shieldz-python/
- Docs / API quickstart: https://shieldz.cash/docs
- Is it safe? (non-custodial proof): https://shieldz.cash/verify
- Node/TypeScript SDK: https://github.com/ShieldZCash/shieldz-sdk

## License

MIT © Deniz Yanbollu / Shieldz
