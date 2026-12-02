from decimal import Decimal, localcontext

import pytest

from app.paying_clients import PayingClients, calculate_paying_clients


def test_clients_at_end_sum_all_three_groups():
    result = calculate_paying_clients(
        42, 300, 750, Decimal("0.33"), Decimal("0.06"), Decimal("0.06")
    )
    assert result.retained == 14
    assert result.viral == 3
    assert result.new_paying == 63
    assert result.clients_at_end == 80


def test_rounds_each_group_up_after_combining_traffic():
    result = calculate_paying_clients(
        10, 1, 11, Decimal("0.23"), Decimal("0.06"), Decimal("0.1")
    )
    assert result == PayingClients(retained=3, viral=1, new_paying=2, clients_at_end=6)


def test_products_straddling_an_integer_keep_full_precision():
    with localcontext(prec=2):
        result = calculate_paying_clients(
            10,
            1,
            9,
            Decimal("0.100000000000000000000000000000000000001"),
            Decimal("0.099999999999999999999999999999999999999"),
            Decimal("0.1"),
        )
    assert result == PayingClients(retained=2, viral=1, new_paying=1, clients_at_end=4)


@pytest.mark.parametrize(
    ("rate", "expected"),
    [(Decimal(0), PayingClients(0, 0, 0, 0)), (Decimal(1), PayingClients(9, 9, 5, 23))],
)
def test_rate_endpoints(rate, expected):
    assert calculate_paying_clients(9, 1, 4, rate, rate, rate) == expected


def test_zero_initial_base_still_converts_combined_traffic():
    result = calculate_paying_clients(
        0, 15, 5, Decimal("1"), Decimal("1"), Decimal("0.25")
    )
    assert result == PayingClients(retained=0, viral=0, new_paying=5, clients_at_end=5)


def test_zero_traffic_still_retains_and_grows_initial_base():
    result = calculate_paying_clients(
        8, 0, 0, Decimal("0.25"), Decimal("0.5"), Decimal("1")
    )
    assert result == PayingClients(retained=2, viral=4, new_paying=0, clients_at_end=6)


@pytest.mark.parametrize(
    "field", ["clients_at_start", "seo_clients", "advertising_clients"]
)
@pytest.mark.parametrize(
    ("invalid", "error"), [(-1, ValueError), (True, TypeError), (1.0, TypeError)]
)
def test_invalid_count(field, invalid, error):
    counts = dict.fromkeys(
        ("clients_at_start", "seo_clients", "advertising_clients"), 0
    )
    counts[field] = invalid
    with pytest.raises(error, match=field):
        calculate_paying_clients(
            **counts,
            retention=Decimal(0),
            virality=Decimal(0),
            payment_conversion=Decimal(0),
        )


@pytest.mark.parametrize("field", ["retention", "virality", "payment_conversion"])
@pytest.mark.parametrize(
    ("invalid", "error"),
    [
        (Decimal("-0.001"), ValueError),
        (Decimal("1.001"), ValueError),
        (Decimal("NaN"), ValueError),
        (Decimal("sNaN"), ValueError),
        (Decimal("Infinity"), ValueError),
        (Decimal("-Infinity"), ValueError),
        (0.5, TypeError),
        (1, TypeError),
    ],
)
def test_invalid_rate_even_with_zero_clients(field, invalid, error):
    rates = dict.fromkeys(("retention", "virality", "payment_conversion"), Decimal(0))
    rates[field] = invalid
    with pytest.raises(error, match=field):
        calculate_paying_clients(0, 0, 0, **rates)
