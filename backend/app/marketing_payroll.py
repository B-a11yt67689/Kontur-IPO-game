"""Base payroll for SEO and advertising teams per act, in dollars."""

from decimal import Decimal

from app.marketing_teams import validate_marketing_team_grades

_RATES = {"junior": 10, "middle": 20, "senior": 40}


def calculate_marketing_payroll(team_grades: list[str] | tuple[str, ...]) -> Decimal:
    """Sum one salary for each marketing team in the combined roster."""
    grades = validate_marketing_team_grades(team_grades)
    return Decimal(sum(_RATES[grade] for grade in grades))
