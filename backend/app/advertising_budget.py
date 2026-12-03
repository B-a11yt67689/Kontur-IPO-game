"""Advertising campaign costs, from the budget formula in Holst section 5."""

from decimal import MAX_EMAX, MAX_PREC, MIN_EMIN, Context, Decimal


def calculate_advertising_budget(
    acquisition_price: Decimal, advertising_clients: int
) -> Decimal:
    """Multiply acquisition price by traffic without rounding the input precision."""
    if not isinstance(acquisition_price, Decimal):
        raise TypeError("acquisition_price must be a Decimal")
    if not acquisition_price.is_finite() or acquisition_price < 0:
        raise ValueError("acquisition_price must be finite and nonnegative")
    if not isinstance(advertising_clients, int) or isinstance(
        advertising_clients, bool
    ):
        raise TypeError("advertising_clients must be an integer")
    if advertising_clients < 0:
        raise ValueError("advertising_clients must be nonnegative")

    exact = Context(prec=MAX_PREC, Emin=MIN_EMIN, Emax=MAX_EMAX)
    return exact.multiply(acquisition_price, advertising_clients)
