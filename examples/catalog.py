"""Sell from a catalog: a product, its price, a payment link, and an invoice
priced from line items.

    SHIELDZ_API_KEY=sk_live_... python examples/catalog.py
"""
import os

from shieldz import Shieldz, ShieldzError

shieldz = Shieldz(
    os.environ["SHIELDZ_API_KEY"],
    # optional, defaults to https://shieldz.cash/api/v1
    base_url=os.environ.get("SHIELDZ_BASE_URL", "https://shieldz.cash/api/v1"),
)

# 1. A product with its price ($49.99)
product = shieldz.products.create(
    name="Blue hoodie",
    description="Heavyweight cotton, unisex.",
    default_price_data={"unit_amount_usd_cents": 4999},
)
print("product", product["id"], product["default_price"]["id"])

# 2. Change the price. Prices never change, so this adds a new price,
#    archives the old one and moves payment links to it.
product = shieldz.products.update(product["id"], default_price_data={"unit_amount_usd_cents": 3999})
price = product["default_price"]
print("new price", price["id"], price["unit_amount_usd_cents"])

# 3. A second price for the same product, then archive it
bundle = shieldz.prices.create(product=product["id"], unit_amount_usd_cents=8999)
shieldz.prices.update(bundle["id"], active=False)
for p in shieldz.prices.list(product=product["id"])["data"]:
    print("price", p["id"], p["unit_amount_usd_cents"], "active" if p["active"] else "archived")

# 4. A payment link: the buyer picks 1-5, and we ask for a shipping address
link = shieldz.payment_links.create(
    line_items=[{
        "product": product["id"],
        "quantity": 1,
        "adjustable_quantity": {"enabled": True, "minimum": 1, "maximum": 5},
    }],
    collect_shipping_address=True,
    after_completion={
        "type": "hosted_confirmation",
        "hosted_confirmation": {"custom_message": "Thanks! We ship within 2 days."},
    },
)
print("link", link["url"])
print(f'buy button: <button data-shieldz-link="{link["id"]}">Buy now</button>')

# 5. Your own server, your own cart: an invoice priced from line items
invoice = shieldz.invoices.create(
    line_items=[
        {"price": price["id"], "quantity": 2},
        {"price_data": {"name": "Gift wrap", "unit_amount_usd_cents": 300}},
    ],
    client_reference_id="A-1043",
)
print("invoice", invoice["id"], invoice["amount_usd_cents"], invoice["pay_url"])

# 6. Turn the link off and archive the product
shieldz.payment_links.update(link["id"], active=False)
shieldz.products.update(product["id"], active=False)

# Errors come back as ShieldzError with a machine-readable code
try:
    shieldz.prices.update(price["id"], unit_amount_usd_cents=1)
except ShieldzError as e:
    print("error", e.status, e.code, e.param)
