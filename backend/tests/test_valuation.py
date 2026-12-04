from decimal import Decimal, localcontext

import pytest

from app.valuation import Valuation, calculate_valuation


@pytest.mark.parametrize(
    ("act", "clients", "balance", "dollars"),
    [(1, 42, "534.14", 1350), (2, 105, "330.84", 1650), (3, 140, "112.64", 1050)],
)
def test_excel_examples(act, clients, balance, dollars):
    result = calculate_valuation(act, 1, clients, Decimal(balance))
    assert result.value_dollars == dollars


def test_json_breakdown():
    result = calculate_valuation(1, 1, 50, Decimal("-67.36"))
    assert result.model_dump(mode="json") == {
        "reputation_points": "1.5",
        "client_points": "3.5",
        "balance_points": -2,
        "early_act_points": 2,
        "total_points": "5.0",
        "value_dollars": "500",
    }
    assert Valuation.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize(("clients", "points"), [(49, "0"), (50, "3.5")])
def test_full_client_groups(clients, points):
    assert calculate_valuation(6, 0, clients, Decimal(0)).client_points == Decimal(
        points
    )


@pytest.mark.parametrize(
    ("balance", "points"),
    [("49.99", 0), ("50.00", 1), ("0", 0), ("-0.01", -1), ("-67.36", -2)],
)
def test_balance_floor(balance, points):
    result = calculate_valuation(6, 0, 0, Decimal(balance))
    assert result.balance_points == points
    assert result.total_points == points
    assert result.value_dollars == points * 100


def test_early_bonus_ends_after_act_two():
    early = calculate_valuation(2, 3, 185, Decimal("526.29"))
    later = calculate_valuation(3, 3, 185, Decimal("526.29"))
    assert early.value_dollars - later.value_dollars == 200


@pytest.mark.parametrize(("balance", "dollars"), [("509.30", 1550), ("759.30", 2050)])
def test_control_scenario(balance, dollars):
    assert calculate_valuation(1, 0, 85, Decimal(balance)).value_dollars == dollars


def test_exact_arithmetic_near_a_cash_threshold():
    with localcontext() as context:
        context.prec = 2
        balance = Decimal("49.9999999999999999999999999999999999999999999999999")
        result = calculate_valuation(3, 10**30 + 1, 50, balance)
    assert result.balance_points == 0
    assert result.total_points == Decimal(15 * 10**29 + 5)
    assert result.value_dollars == Decimal(15 * 10**31 + 500)


@pytest.mark.parametrize(
    ("act", "reputation", "clients", "balance", "error"),
    [
        (0, 0, 0, Decimal(0), ValueError),
        (7, 0, 0, Decimal(0), ValueError),
        (True, 0, 0, Decimal(0), TypeError),
        (1, -1, 0, Decimal(0), ValueError),
        (1, False, 0, Decimal(0), TypeError),
        (1, 0, -1, Decimal(0), ValueError),
        (1, 0, 50.0, Decimal(0), TypeError),
        (1, 0, 0, 49.99, TypeError),
        (1, 0, 0, Decimal("NaN"), ValueError),
        (1, 0, 0, Decimal("Infinity"), ValueError),
    ],
)
def test_invalid_inputs(act, reputation, clients, balance, error):
    with pytest.raises(error):
        calculate_valuation(act, reputation, clients, balance)
