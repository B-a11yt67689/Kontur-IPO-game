"""Base development payroll per act, in dollars."""

from decimal import Decimal

_RATES = {"junior": 25, "middle": 40, "senior": 65}


def calculate_development_payroll(
    hired_development_team_grades: list[str] | tuple[str, ...],
) -> Decimal:
    """Sum one salary per hired team at its grade's base rate."""
    if not isinstance(hired_development_team_grades, (list, tuple)):
        raise TypeError("hired_development_team_grades must be a list or tuple")
    total = 0
    for grade in hired_development_team_grades:
        if not isinstance(grade, str) or grade not in _RATES:
            raise ValueError(f"Unknown development team grade: {grade!r}")
        total += _RATES[grade]
    return Decimal(total)
