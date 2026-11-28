from decimal import Decimal

import pytest

from app.metric_tracks import get_metric_value


@pytest.mark.parametrize(
    "position, values",
    [
        (1, "1.2 1.9 0.06 0.3 0.06"),
        (2, "1.3 1.95 0.065 0.33 0.09"),
        (3, "1.4 2.0 0.07 0.36 0.12"),
        (4, "1.5 2.05 0.075 0.39 0.15"),
        (5, "1.6 2.1 0.08 0.42 0.18"),
        (6, "1.65 2.15 0.085 0.45 0.21"),
        (7, "1.7 2.2 0.09 0.47 0.23"),
        (8, "1.75 2.25 0.095 0.49 0.25"),
        (9, "1.8 2.3 0.1 0.51 0.27"),
        (10, "1.85 2.35 0.105 0.53 0.29"),
        (11, "1.9 2.4 0.11 0.55 0.31"),
        (12, "1.95 2.45 0.115 0.57 0.33"),
        (13, "2.0 2.5 0.12 0.59 0.35"),
        (14, "2.05 2.55 0.125 0.61 0.37"),
        (15, "2.1 2.6 0.13 0.64 0.39"),
        (16, "2.15 2.65 0.135 0.67 0.41"),
        (17, "2.2 2.7 0.14 0.7 0.43"),
        (18, "2.25 2.75 0.145 0.73 0.45"),
        (19, "2.3 2.8 0.15 0.75 0.47"),
        (20, "2.35 2.85 0.155 0.77 0.49"),
    ],
)
def test_holst_values_at_position(position, values):
    codes = (
        "orders_per_client",
        "average_price",
        "payment_conversion",
        "retention",
        "virality",
    )
    for code, expected in zip(codes, values.split(), strict=True):
        result = get_metric_value(code, position)
        assert isinstance(result, Decimal)
        assert result == Decimal(expected), (code, position)


@pytest.mark.parametrize("position", [-1, 0, 21])
def test_rejects_out_of_range_position(position):
    with pytest.raises(ValueError):
        get_metric_value("retention", position)


@pytest.mark.parametrize("position", [True, False, 1.0, Decimal(1), "1", None])
def test_rejects_non_integer_position(position):
    with pytest.raises(TypeError):
        get_metric_value("retention", position)


@pytest.mark.parametrize("code", ["", "clients", "Virality"])
def test_rejects_unknown_code(code):
    with pytest.raises(ValueError):
        get_metric_value(code, 1)


@pytest.mark.parametrize("code", [None, 1, []])
def test_rejects_non_string_code(code):
    with pytest.raises(TypeError):
        get_metric_value(code, 1)
