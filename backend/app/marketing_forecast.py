"""Pure financial forecasts for first-act marketing scenarios."""

from dataclasses import dataclass
from decimal import Decimal

from app.act_one_schemas import ActOneSnapshot
from app.development_payroll import calculate_development_payroll
from app.marketing_scenario import (
    MarketingResult,
    MarketingScenario,
    calculate_marketing_scenario,
)
from app.paying_clients import PayingClients
from app.pnl import PnlInputs, PnlResult, calculate_act_pnl
from app.snapshot_clients import predict_paying_clients
from app.support_payroll import calculate_support_payroll


@dataclass(frozen=True)
class MarketingForecast:
    marketing: MarketingResult
    paying_clients: PayingClients
    pnl: PnlResult
    development_payroll: Decimal
    support_payroll: Decimal


def calculate_marketing_forecast(
    snapshot: ActOneSnapshot, scenario: MarketingScenario
) -> MarketingForecast:
    """Compose current snapshot values and hypothetical marketing inputs."""
    marketing = calculate_marketing_scenario(snapshot.act_number, scenario)
    paying_clients = predict_paying_clients(
        snapshot, marketing.seo_clients, marketing.advertising_clients
    )
    development_payroll = calculate_development_payroll(
        snapshot.hired_development_team_grades
    )
    support = calculate_support_payroll(paying_clients.clients_at_end)
    pnl = calculate_act_pnl(
        PnlInputs(
            act_number=snapshot.act_number,
            average_price=snapshot.metrics.average_price.value,
            orders_per_client=snapshot.metrics.orders_per_client.value,
            clients=paying_clients.clients_at_end,
            advertising_budget=marketing.advertising_budget,
            marketing_payroll=marketing.marketing_payroll,
            development_payroll=development_payroll,
            support_payroll=support.payroll,
            balance_at_start=snapshot.balance,
        )
    )
    return MarketingForecast(
        marketing, paying_clients, pnl, development_payroll, support.payroll
    )
