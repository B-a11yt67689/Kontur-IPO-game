from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.act_one_schemas import (
    ActOneSnapshot,
    MetricSnapshot,
    ProductMetricsSnapshot,
    StartingBonusSnapshot,
)
from app.marketing_forecast import MarketingForecast, calculate_marketing_forecast
from app.marketing_scenario import (
    AdvertisingCampaign,
    MarketingResult,
    MarketingScenario,
)
from app.metric_tracks import get_metric_value
from app.paying_clients import PayingClients
from app.pnl import PnlResult


@pytest.fixture
def snapshot():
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
        balance=Decimal("675"),
        clients=60,
        action_points=130,
        hiring_level=0,
        hiring_capacity=2,
        hired_development_team_grades=["junior", "junior"],
        experiments_per_development_team=3,
        starting_bonus=StartingBonusSnapshot(
            roll=6,
            code="payment_conversion",
            description="+1 шаг конверсии в оплату один раз",
            available=True,
        ),
        metrics=ProductMetricsSnapshot(**metrics),
    )


@pytest.fixture
def scenario():
    return MarketingScenario(["junior"], AdvertisingCampaign("junior", 11, 750))


def test_financial_forecast_acceptance_example(snapshot, scenario):
    assert calculate_marketing_forecast(snapshot, scenario) == MarketingForecast(
        marketing=MarketingResult(300, 750, Decimal("97.50"), Decimal(20)),
        paying_clients=PayingClients(18, 4, 63, 85),
        development_payroll=Decimal(50),
        support_payroll=Decimal(60),
        pnl=PnlResult(
            arpc=Decimal("2.28"),
            gross_revenue=Decimal("193.80"),
            unit_cogs=Decimal("1"),
            total_cogs=Decimal("102"),
            business_costs=Decimal("30"),
            operating_costs=Decimal("160"),
            result=Decimal("-165.70"),
            balance_after_result=Decimal("509.30"),
        ),
    )


def test_forecast_preserves_cents_with_large_advertising_traffic(snapshot):
    scenario = MarketingScenario(["junior"], AdvertisingCampaign("junior", 11, 10**28))

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert forecast.pnl.gross_revenue == Decimal("1368000000000000000000000091.20")
    assert forecast.pnl.total_cogs == Decimal("720000000000000000000000048.0")
    assert forecast.pnl.result == Decimal("-652000000000000000000000406.80")
    assert forecast.pnl.balance_after_result == Decimal(
        "-651999999999999999999999731.80"
    )


@pytest.mark.parametrize(
    ("traffic", "clients", "operating_costs", "result", "balance"),
    [
        (2133, 150, "150", "-265.29", "409.71"),
        (2134, 151, "190", "-304.34", "370.66"),
    ],
)
def test_support_uses_final_paying_clients_at_boundary(
    snapshot, traffic, clients, operating_costs, result, balance
):
    scenario = MarketingScenario([], AdvertisingCampaign("junior", 11, traffic))

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert forecast.paying_clients.clients_at_end == clients
    # Marketing 10 + development 50 + business 30; support is 60 or 100.
    assert forecast.pnl.operating_costs == Decimal(operating_costs)
    assert forecast.pnl.result == Decimal(result)
    assert forecast.pnl.balance_after_result == Decimal(balance)


@pytest.mark.parametrize(
    ("metric", "value", "clients", "revenue", "cogs", "result"),
    [
        ("average_price", "2.1", 85, "214.20", "102", "-145.30"),
        ("orders_per_client", "1.3", 85, "209.95", "110.5", "-158.05"),
        ("payment_conversion", "0.065", 91, "207.48", "109.2", "-159.22"),
        ("retention", "0.33", 87, "198.36", "104.4", "-163.54"),
        ("virality", "0.09", 87, "198.36", "104.4", "-163.54"),
    ],
)
def test_forecast_uses_current_metric_values(
    snapshot, scenario, metric, value, clients, revenue, cogs, result
):
    # Keep the old track position so a track lookup cannot replace current values.
    getattr(snapshot.metrics, metric).value = Decimal(value)

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert forecast.paying_clients.clients_at_end == clients
    assert forecast.pnl.gross_revenue == Decimal(revenue)
    assert forecast.pnl.total_cogs == Decimal(cogs)
    assert forecast.pnl.result == Decimal(result)


def test_forecast_uses_current_initial_client_base(snapshot, scenario):
    snapshot.clients = 70

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert forecast.paying_clients == PayingClients(21, 5, 63, 89)
    assert forecast.pnl.gross_revenue == Decimal("202.92")
    assert forecast.pnl.result == Decimal("-161.38")


@pytest.mark.parametrize(
    ("grades", "operating", "result"),
    [([], "110", "-115.70"), (["middle", "senior"], "215", "-220.70")],
)
def test_forecast_uses_current_development_roster(
    snapshot, scenario, grades, operating, result
):
    snapshot.hired_development_team_grades = grades

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert forecast.pnl.operating_costs == Decimal(operating)
    assert forecast.pnl.result == Decimal(result)


def test_forecast_uses_current_balance_without_rounding(snapshot, scenario):
    snapshot.balance = Decimal("-12.345")

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert forecast.pnl.result == Decimal("-165.70")
    assert forecast.pnl.balance_after_result == Decimal("-178.045")


def test_advertising_budget_is_deducted_exactly_once(snapshot, scenario):
    cheaper = MarketingScenario(["junior"], AdvertisingCampaign("junior", 20, 750))
    original = calculate_marketing_forecast(snapshot, scenario)
    discounted = calculate_marketing_forecast(snapshot, cheaper)

    assert discounted.paying_clients == original.paying_clients
    assert discounted.marketing.advertising_budget == Decimal("52.50")
    assert discounted.pnl.operating_costs == original.pnl.operating_costs
    assert discounted.pnl.gross_revenue == original.pnl.gross_revenue
    assert discounted.pnl.result - original.pnl.result == Decimal("45")
    assert (
        discounted.pnl.balance_after_result - original.pnl.balance_after_result
        == Decimal("45")
    )


def test_preview_without_advertising(snapshot):
    forecast = calculate_marketing_forecast(snapshot, MarketingScenario(["junior"]))

    assert forecast.marketing == MarketingResult(300, 0, Decimal(0), Decimal(10))
    assert forecast.paying_clients == PayingClients(18, 4, 18, 40)
    assert forecast.pnl.gross_revenue == Decimal("91.20")
    assert forecast.pnl.result == Decimal("-106.80")
    assert forecast.pnl.balance_after_result == Decimal("568.20")


def test_forecast_preserves_inputs_and_is_repeatable(snapshot, scenario):
    original_snapshot = snapshot.model_copy(deep=True)
    original_scenario = deepcopy(scenario)

    forecast = calculate_marketing_forecast(snapshot, scenario)

    assert calculate_marketing_forecast(snapshot, scenario) == forecast
    assert snapshot == original_snapshot
    assert scenario == original_scenario


@pytest.mark.parametrize("field", ["marketing", "paying_clients", "pnl"])
def test_forecast_is_frozen(snapshot, scenario, field):
    forecast = calculate_marketing_forecast(snapshot, scenario)

    with pytest.raises(FrozenInstanceError):
        setattr(forecast, field, None)
