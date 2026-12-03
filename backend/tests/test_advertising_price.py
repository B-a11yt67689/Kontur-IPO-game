from decimal import Decimal

import pytest

from app.advertising_price import calculate_advertising_price


@pytest.mark.parametrize("act_number", range(1, 8))
@pytest.mark.parametrize(
    ("grade", "first_roll", "last_roll", "prices"),
    [
        ("junior", 20, 20, (".07", ".07", ".08", ".08", ".09", ".10", ".12")),
        ("junior", 18, 19, (".09", ".09", ".10", ".10", ".11", ".12", ".14")),
        ("junior", 15, 17, (".10", ".10", ".11", ".11", ".12", ".13", ".15")),
        ("junior", 12, 14, (".11", ".11", ".12", ".12", ".14", ".15", ".17")),
        ("junior", 1, 11, (".13", ".13", ".14", ".14", ".16", ".18", ".20")),
        ("middle", 17, 20, (".07", ".07", ".08", ".08", ".09", ".10", ".12")),
        ("middle", 13, 16, (".09", ".09", ".10", ".10", ".11", ".12", ".14")),
        ("middle", 7, 12, (".10", ".10", ".11", ".11", ".12", ".13", ".15")),
        ("middle", 1, 6, (".11", ".11", ".12", ".12", ".14", ".15", ".17")),
        ("senior", 15, 20, (".07", ".07", ".08", ".08", ".09", ".10", ".12")),
        ("senior", 10, 14, (".09", ".09", ".10", ".10", ".11", ".12", ".14")),
        ("senior", 1, 9, (".10", ".10", ".11", ".11", ".12", ".13", ".15")),
    ],
)
def test_advertising_price_matrix(
    act_number: int,
    grade: str,
    first_roll: int,
    last_roll: int,
    prices: tuple[str, ...],
) -> None:
    for roll in range(first_roll, last_roll + 1):
        result = calculate_advertising_price(act_number, grade, roll)
        assert isinstance(result, Decimal)
        assert result == Decimal(prices[act_number - 1])


@pytest.mark.parametrize("act_number", [-1, 0, 8, 10**30])
def test_invalid_act_number(act_number: int) -> None:
    with pytest.raises(ValueError):
        calculate_advertising_price(act_number, "junior", 1)


@pytest.mark.parametrize("roll", [-1, 0, 21, 10**30])
def test_invalid_roll(roll: int) -> None:
    with pytest.raises(ValueError):
        calculate_advertising_price(1, "junior", roll)


@pytest.mark.parametrize("value", [False, True, 1.0, Decimal("1"), "1", None])
@pytest.mark.parametrize("field", ["act_number", "roll"])
def test_invalid_integer_type(field: str, value: object) -> None:
    arguments = {"act_number": 1, "grade": "junior", "roll": 1}
    arguments[field] = value
    with pytest.raises(TypeError):
        calculate_advertising_price(**arguments)


@pytest.mark.parametrize(
    "grade", ["", "Junior", " junior", "senior ", "lead", None, 1, True, [], {}]
)
def test_invalid_grade(grade: object) -> None:
    with pytest.raises(ValueError):
        calculate_advertising_price(1, grade, 1)
