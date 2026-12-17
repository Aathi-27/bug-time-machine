"""Stand-ins for the services a real handler would call over the network."""

PRICES = {
    "SKU-KAJU": {"unit_price": 420, "currency": "INR"},
    "SKU-GHEE": {"unit_price": 640, "currency": "INR"},
    "SKU-JAGGERY": {"unit_price": 90, "currency": "INR"},
}

FX = {"INR": 1.0, "USD": 0.012, "EUR": 0.011}


class UnknownCurrency(Exception):
    pass


class PricingClient:
    """A real client: answers from a table, or fails."""

    def get_price(self, sku):
        if sku not in PRICES:
            raise KeyError("no price for %r" % (sku,))
        return dict(PRICES[sku])

    def fx_rate(self, currency):
        if currency not in FX:
            raise UnknownCurrency("unsupported currency %r" % (currency,))
        return FX[currency]
