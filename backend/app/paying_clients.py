"""Paying clients per act, from the client formulas in Holst section 6."""

from dataclasses import dataclass
from decimal import MAX_EMAX, MAX_PREC, MIN_EMIN, ROUND_CEILING, Context, Decimal


@dataclass(frozen=True)
class PayingClients:
    retained: int
    viral: int
    new_paying: int
    clients_at_end: int


def _rounded_group(clients: int, rate: Decimal) -> int:
    # Keep the exact product until ceiling, including values just above an integer.
    exact = Context(prec=MAX_PREC, Emin=MIN_EMIN, Emax=MAX_EMAX)
    product = exact.multiply(clients, rate)
    return int(product.to_integral_value(rounding=ROUND_CEILING, context=exact))


def calculate_paying_clients(
    clients_at_start: int,
    seo_clients: int,
    advertising_clients: int,
    retention: Decimal,
    virality: Decimal,
    payment_conversion: Decimal,
) -> PayingClients:
    """Round each group up to whole clients, then add the three groups."""
    for name, count in (
        ("clients_at_start", clients_at_start),
        ("seo_clients", seo_clients),
        ("advertising_clients", advertising_clients),
    ):
        if not isinstance(count, int) or isinstance(count, bool):
            raise TypeError(f"{name} must be an integer")
        if count < 0:
            raise ValueError(f"{name} must be nonnegative")
    for name, rate in (
        ("retention", retention),
        ("virality", virality),
        ("payment_conversion", payment_conversion),
    ):
        if not isinstance(rate, Decimal):
            raise TypeError(f"{name} must be a Decimal")
        if not rate.is_finite() or not 0 <= rate <= 1:
            raise ValueError(f"{name} must be finite and between 0 and 1")

    retained = _rounded_group(clients_at_start, retention)
    viral = _rounded_group(clients_at_start, virality)
    new_paying = _rounded_group(seo_clients + advertising_clients, payment_conversion)
    return PayingClients(retained, viral, new_paying, retained + viral + new_paying)
