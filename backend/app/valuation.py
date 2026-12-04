"""Intermediate company valuation from Excel sheet «9 Стоимость компании»."""

from decimal import MAX_EMAX, MAX_PREC, MIN_EMIN, Context, Decimal, localcontext
from math import floor

from pydantic import BaseModel, ConfigDict


class Valuation(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    reputation_points: Decimal
    client_points: Decimal
    balance_points: int
    early_act_points: int
    total_points: Decimal
    value_dollars: Decimal


def calculate_valuation(
    act_number: int,
    reputation_level: int,
    clients_at_end: int,
    balance_after_financing: Decimal,
) -> Valuation:
    """Return the four score contributions and the resulting dollar value."""
    for name, value in (
        ("act_number", act_number),
        ("reputation_level", reputation_level),
        ("clients_at_end", clients_at_end),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} must be an integer")
        if value < 0:
            raise ValueError(f"{name} must be nonnegative")
    if not 1 <= act_number <= 6:
        raise ValueError("act_number must be between 1 and 6")
    if not isinstance(balance_after_financing, Decimal):
        raise TypeError("balance_after_financing must be a Decimal")
    if not balance_after_financing.is_finite():
        raise ValueError("balance_after_financing must be finite")

    # Flooring whole dollars first keeps the division exact at either side of zero.
    balance_points = floor(balance_after_financing) // 50
    early_act_points = 2 if act_number <= 2 else 0
    with localcontext(Context(prec=MAX_PREC, Emin=MIN_EMIN, Emax=MAX_EMAX)):
        reputation_points = reputation_level * Decimal("1.5")
        client_points = (clients_at_end // 50) * Decimal("3.5")
        total_points = (
            reputation_points + client_points + balance_points + early_act_points
        )
        value_dollars = (total_points * 100).to_integral_exact()

    return Valuation(
        reputation_points=reputation_points,
        client_points=client_points,
        balance_points=balance_points,
        early_act_points=early_act_points,
        total_points=total_points,
        value_dollars=value_dollars,
    )
