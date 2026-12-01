from decimal import Decimal

import pytest

from app.support_payroll import calculate_support_payroll


@pytest.mark.parametrize(
    ("clients", "headcount", "payroll"),
    [
        (0, 12, 60),
        (150, 12, 60),
        (151, 20, 100),
        (250, 20, 100),
        (251, 30, 150),
        (350, 30, 150),
        (351, 40, 200),
        (450, 40, 200),
        (451, 50, 250),
        (550, 50, 250),
        (551, 60, 300),
        (650, 60, 300),
        (651, 70, 350),
        (10**30, 70, 350),
    ],
)
def test_support_payroll(clients: int, headcount: int, payroll: int) -> None:
    result = calculate_support_payroll(clients)
    assert result.headcount == headcount
    assert isinstance(result.payroll, Decimal)
    assert result.payroll == Decimal(payroll)


def test_negative_client_count() -> None:
    with pytest.raises(ValueError):
        calculate_support_payroll(-1)


@pytest.mark.parametrize(
    "clients", [False, True, 150.0, 150.5, Decimal("150"), "150", None]
)
def test_invalid_client_count_type(clients: object) -> None:
    with pytest.raises(TypeError):
        calculate_support_payroll(clients)
