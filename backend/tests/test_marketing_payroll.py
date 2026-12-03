from decimal import Decimal, localcontext

import pytest

from app.marketing_payroll import calculate_marketing_payroll


@pytest.mark.parametrize("roster_type", [list, tuple])
@pytest.mark.parametrize(
    ("grades", "expected"),
    [
        ([], 0),
        (["junior"], 10),
        (["middle"], 20),
        (["senior"], 40),
        (["junior", "junior"], 20),
        (["junior", "middle", "senior"], 70),
        (["senior", "junior", "middle", "senior"], 110),
    ],
)
def test_marketing_payroll(
    roster_type: type, grades: list[str], expected: int
) -> None:
    result = calculate_marketing_payroll(roster_type(grades))
    assert isinstance(result, Decimal)
    assert result == Decimal(expected)


def test_marketing_payroll_preserves_roster() -> None:
    grades = ["senior", "junior", "middle", "junior"]
    original = grades.copy()
    assert calculate_marketing_payroll(grades) == Decimal(80)
    assert grades == original


def test_marketing_payroll_is_exact_with_small_decimal_context() -> None:
    with localcontext() as context:
        context.prec = 1
        assert calculate_marketing_payroll(["senior"] * 3) == Decimal(120)


@pytest.mark.parametrize("roster_type", [list, tuple])
@pytest.mark.parametrize(
    "grade", ["", "Junior", " junior", "senior ", "intern", None, True, 1, [], {}]
)
def test_invalid_grade_rejects_whole_roster(roster_type: type, grade: object) -> None:
    with pytest.raises(ValueError):
        calculate_marketing_payroll(roster_type(["middle", grade, "junior"]))


@pytest.mark.parametrize(
    "grades", [None, False, 1, "junior", {"junior"}, {"junior": 1}, iter(["junior"])]
)
def test_invalid_roster_type(grades: object) -> None:
    with pytest.raises(TypeError):
        calculate_marketing_payroll(grades)
