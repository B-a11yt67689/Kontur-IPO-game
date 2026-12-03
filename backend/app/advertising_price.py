"""Advertising acquisition prices by act, marketing grade and d20 roll."""

from decimal import Decimal

from app.marketing_teams import validate_marketing_grade

_MINIMUM_ROLLS = {
    "junior": (20, 18, 15, 12, 1),
    "middle": (17, 13, 7, 1),
    "senior": (15, 10, 1),
}
_PRICES = tuple(
    tuple(Decimal(price) for price in row)
    for row in (
        ("0.07", "0.07", "0.08", "0.08", "0.09", "0.10", "0.12"),
        ("0.09", "0.09", "0.10", "0.10", "0.11", "0.12", "0.14"),
        ("0.10", "0.10", "0.11", "0.11", "0.12", "0.13", "0.15"),
        ("0.11", "0.11", "0.12", "0.12", "0.14", "0.15", "0.17"),
        ("0.13", "0.13", "0.14", "0.14", "0.16", "0.18", "0.20"),
    )
)


def calculate_advertising_price(act_number: int, grade: str, roll: int) -> Decimal:
    """Return the price in dollars for one advertising acquisition."""
    if isinstance(act_number, bool) or not isinstance(act_number, int):
        raise TypeError("act_number must be an integer")
    if not 1 <= act_number <= 7:
        raise ValueError("act_number must be between 1 and 7")
    if isinstance(roll, bool) or not isinstance(roll, int):
        raise TypeError("roll must be an integer")
    if not 1 <= roll <= 20:
        raise ValueError("roll must be between 1 and 20")
    validated_grade = validate_marketing_grade(grade)
    for row, minimum_roll in enumerate(_MINIMUM_ROLLS[validated_grade]):
        if roll >= minimum_roll:
            return _PRICES[row][act_number - 1]
    raise AssertionError("Validated d20 roll must match a price row")
