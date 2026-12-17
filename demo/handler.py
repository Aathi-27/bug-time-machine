"""The demo app's business logic. Pure: it only talks to ctx["clients"]."""
from __future__ import annotations


def handle_order(request, ctx):
    body = request["body"]
    pricing = ctx["clients"]["pricing"]

    total = 0
    for item in body["items"]:
        price = pricing.get_price(item["sku"])
        total += price["unit_price"] * item["qty"]

    # The bug: the currency is trusted, and the fx call happens after the
    # price calls, so the crash needs both answers to reproduce.
    rate = pricing.fx_rate(body["currency"])
    return {"order_id": body["order_id"], "total_inr": int(round(total * rate))}
