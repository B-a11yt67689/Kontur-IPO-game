from dataclasses import replace
from decimal import Decimal

import pytest

from app.act_one_baseline import build_act_one_baseline
from app.development_payroll import calculate_development_payroll


@pytest.mark.parametrize(
    ("grades", "expected"),
    [
        ([], 0),
        (["junior"], 25),
        (["middle"], 40),
        (["senior"], 65),
        (["senior", "junior", "middle", "senior"], 195),
    ],
)
def test_development_payroll(grades: list[str], expected: int) -> None:
    result = calculate_development_payroll(grades)
    assert isinstance(result, Decimal)
    assert result == Decimal(expected)


def test_unknown_grade_rejects_whole_roster() -> None:
    with pytest.raises(ValueError, match="intern"):
        calculate_development_payroll(["middle", "intern", "junior"])


def test_act_one_capacity_increase_keeps_two_juniors_payroll() -> None:
    initial = build_act_one_baseline()
    upgraded = replace(initial, hiring_capacity=3)
    assert initial.hiring_capacity == 2
    for state in (initial, upgraded):
        payroll = calculate_development_payroll(state.hired_development_team_grades)
        assert payroll == Decimal(50)
