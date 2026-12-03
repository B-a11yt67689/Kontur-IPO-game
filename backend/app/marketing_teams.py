"""Shared validation for SEO and advertising team grades."""

from typing import Literal, cast

MarketingGrade = Literal["junior", "middle", "senior"]

_GRADES = ("junior", "middle", "senior")


def validate_marketing_grade(grade: str) -> MarketingGrade:
    """Return a known marketing grade, rejecting invalid values."""
    if not isinstance(grade, str) or grade not in _GRADES:
        raise ValueError(f"Unknown marketing team grade: {grade!r}")
    return cast(MarketingGrade, grade)


def validate_marketing_team_grades(
    grades: list[str] | tuple[str, ...],
) -> tuple[MarketingGrade, ...]:
    """Validate a list or tuple of grades and return an immutable roster."""
    if not isinstance(grades, (list, tuple)):
        raise TypeError("marketing team grades must be a list or tuple")
    return tuple(validate_marketing_grade(grade) for grade in grades)
