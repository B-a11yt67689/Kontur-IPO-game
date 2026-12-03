from decimal import Decimal, Inexact, Rounded, localcontext

import pytest

from app.advertising_budget import calculate_advertising_budget


@pytest.mark.parametrize(
    ("price", "clients", "expected"),
    [
        ("0.13", 750, "97.50"),
        ("0.08", 1320, "105.60"),
        ("0.13", 0, "0.00"),
        ("0.00", 750, "0.00"),
        ("0", 0, "0"),
        ("0.12345", 3, "0.37035"),
        ("1.2300", 10, "12.3000"),
        ("2.5", 1, "2.5"),
    ],
)
def test_exact_campaign_budget(price, clients, expected):
    result = calculate_advertising_budget(Decimal(price), clients)

    assert isinstance(result, Decimal)
    assert result.as_tuple() == Decimal(expected).as_tuple()


def test_preserves_precision_without_changing_caller_context():
    with localcontext(prec=2) as caller:
        caller.traps[Inexact] = True
        caller.traps[Rounded] = True
        caller.Emax = 2
        caller.Emin = -2
        before = repr(caller)

        result = calculate_advertising_budget(
            Decimal("123456789.123456789123456789"), 1000000001
        )

        assert result == Decimal("123456789246913578.246913578123456789")
        assert repr(caller) == before


@pytest.mark.parametrize("clients", [0, 5])
@pytest.mark.parametrize(
    ("invalid", "error"),
    [
        (Decimal("-0.01"), ValueError),
        (Decimal("NaN"), ValueError),
        (Decimal("sNaN"), ValueError),
        (Decimal("Infinity"), ValueError),
        (Decimal("-Infinity"), ValueError),
        (0.13, TypeError),
        (1, TypeError),
        (True, TypeError),
        ("0.13", TypeError),
        (None, TypeError),
    ],
)
def test_rejects_invalid_price_even_with_zero_traffic(invalid, error, clients):
    with pytest.raises(error, match="acquisition_price"):
        calculate_advertising_budget(invalid, clients)


@pytest.mark.parametrize("price", [Decimal("0"), Decimal("0.13")])
@pytest.mark.parametrize(
    ("invalid", "error"),
    [
        (-1, ValueError),
        (True, TypeError),
        (False, TypeError),
        (1.5, TypeError),
        (1.0, TypeError),
        (Decimal("1"), TypeError),
        ("1", TypeError),
        (None, TypeError),
    ],
)
def test_rejects_invalid_traffic_even_with_zero_price(price, invalid, error):
    with pytest.raises(error, match="advertising_clients"):
        calculate_advertising_budget(price, invalid)
