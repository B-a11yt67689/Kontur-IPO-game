"""Base support headcount and payroll per act, in dollars."""

from bisect import bisect_left
from dataclasses import dataclass
from decimal import Decimal

_CLIENT_UPPER_BOUNDS = (150, 250, 350, 450, 550, 650)
_HEADCOUNTS = (12, 20, 30, 40, 50, 60, 70)
_DOLLARS_PER_EMPLOYEE = 5


@dataclass(frozen=True)
class SupportPayroll:
    headcount: int
    payroll: Decimal


def calculate_support_payroll(clients_at_end: int) -> SupportPayroll:
    """Calculate support costs from the final client count for the act."""
    if isinstance(clients_at_end, bool) or not isinstance(clients_at_end, int):
        raise TypeError("clients_at_end must be an integer")
    if clients_at_end < 0:
        raise ValueError("clients_at_end must be nonnegative")
    headcount = _HEADCOUNTS[bisect_left(_CLIENT_UPPER_BOUNDS, clients_at_end)]
    return SupportPayroll(headcount, Decimal(headcount * _DOLLARS_PER_EMPLOYEE))
