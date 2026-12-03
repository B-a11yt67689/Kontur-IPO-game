from datetime import UTC, datetime
from decimal import Decimal, localcontext
from uuid import uuid4

import pytest

from app.act_one_baseline import build_act_one_baseline
from app.act_one_schemas import (
    ActOneSnapshot,
    MetricSnapshot,
    ProductMetricsSnapshot,
    StartingBonusSnapshot,
)
from app.metric_tracks import get_metric_value
from app.paying_clients import PayingClients
from app.snapshot_clients import predict_paying_clients


@pytest.fixture
def snapshot():
    baseline = build_act_one_baseline()
    metrics = {
        code: MetricSnapshot(position=1, value=get_metric_value(code, 1))
        for code in (
            "orders_per_client",
            "average_price",
            "payment_conversion",
            "retention",
            "virality",
        )
    }
    return ActOneSnapshot(
        session_id=uuid4(),
        started_at=datetime(2026, 12, 3, tzinfo=UTC),
        balance=baseline.balance,
        clients=baseline.clients,
        action_points=baseline.available_action_points,
        hiring_level=baseline.hiring_level,
        hiring_capacity=baseline.hiring_capacity,
        hired_development_team_grades=list(baseline.hired_development_team_grades),
        experiments_per_development_team=baseline.experiments_per_development_team,
        starting_bonus=StartingBonusSnapshot(
            roll=6,
            code="payment_conversion",
            description="+1 шаг конверсии в оплату один раз",
            available=True,
        ),
        metrics=ProductMetricsSnapshot(**metrics),
    )


@pytest.mark.parametrize(
    ("clients", "conversion_position", "expected"),
    [
        (60, 1, PayingClients(18, 4, 63, 85)),
        (60, 2, PayingClients(18, 4, 69, 91)),
        (70, 1, PayingClients(21, 5, 63, 89)),
    ],
)
def test_forecast_matches_current_snapshot(
    snapshot, clients, conversion_position, expected
):
    snapshot.clients = clients
    snapshot.metrics.payment_conversion = MetricSnapshot(
        position=conversion_position,
        value=get_metric_value("payment_conversion", conversion_position),
    )
    before = snapshot.model_copy(deep=True)

    result = predict_paying_clients(snapshot, 300, 750)

    assert result == expected
    assert snapshot == before


@pytest.mark.parametrize(
    ("metric", "value", "expected"),
    [
        ("retention", "0.31", PayingClients(19, 4, 63, 86)),
        ("virality", "0.07", PayingClients(18, 5, 63, 86)),
        ("payment_conversion", "0.065", PayingClients(18, 4, 69, 91)),
    ],
)
def test_reads_current_values_instead_of_looking_up_positions(
    snapshot, metric, value, expected
):
    # Leave position at 1 so reading its track value would give the wrong result.
    getattr(snapshot.metrics, metric).value = Decimal(value)
    before = snapshot.model_copy(deep=True)

    assert predict_paying_clients(snapshot, 300, 750) == expected
    assert snapshot == before


def test_preserves_separate_group_ceiling_with_small_decimal_context(snapshot):
    snapshot.clients = 10
    snapshot.metrics.retention.value = Decimal(
        "0.100000000000000000000000000000000000001"
    )
    snapshot.metrics.virality.value = Decimal(
        "0.099999999999999999999999999999999999999"
    )
    snapshot.metrics.payment_conversion.value = Decimal("0.1")

    with localcontext(prec=2):
        result = predict_paying_clients(snapshot, 1, 9)

    assert result == PayingClients(2, 1, 1, 4)


def test_combines_traffic_before_rounding_conversion(snapshot):
    snapshot.clients = 0
    snapshot.metrics.payment_conversion.value = Decimal("0.1")

    assert predict_paying_clients(snapshot, 1, 11) == PayingClients(0, 0, 2, 2)


def test_zero_traffic_still_retains_and_grows_current_client_base(snapshot):
    assert predict_paying_clients(snapshot, 0, 0) == PayingClients(18, 4, 0, 22)


@pytest.mark.parametrize("field", ["clients", "seo_clients", "advertising_clients"])
@pytest.mark.parametrize(
    ("invalid", "error"),
    [(-1, ValueError), (True, TypeError), (False, TypeError), (1.5, TypeError)],
)
def test_inherits_count_validation(snapshot, field, invalid, error):
    counts = {"seo_clients": 0, "advertising_clients": 0}
    if field == "clients":
        snapshot = snapshot.model_copy(update={"clients": invalid})
        error_field = "clients_at_start"
    else:
        counts[field] = invalid
        error_field = field
    before = snapshot.model_copy(deep=True)

    with pytest.raises(error, match=error_field):
        predict_paying_clients(snapshot, **counts)

    assert snapshot == before
