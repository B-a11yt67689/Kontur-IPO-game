"""Freeze the first act's confirmed operating inputs and financial result."""

from decimal import Decimal

from pydantic import BaseModel

from app.act_one_schemas import (
    ActOneSnapshot,
    PayingClientsResult,
    ProductMetricsSnapshot,
)
from app.marketing_forecast import calculate_marketing_forecast
from app.marketing_scenario import MarketingScenario


class OperatingInputs(BaseModel):
    clients_at_start: int
    balance_at_start: Decimal
    metrics: ProductMetricsSnapshot
    development_team_grades: list[str]
    seo_team_grades: list[str]
    advertising_grade: str | None
    advertising_roll: int | None
    advertising_clients: int


class ActualPnl(PayingClientsResult):
    clients_at_start: int
    seo_clients: int
    advertising_clients: int
    arpc: Decimal
    unit_cogs: Decimal
    gross_revenue: Decimal
    total_cogs: Decimal
    advertising_budget: Decimal
    marketing_payroll: Decimal
    development_payroll: Decimal
    support_payroll: Decimal
    business_costs: Decimal
    operating_costs: Decimal
    operating_result: Decimal
    balance_at_start: Decimal
    balance_after_operations: Decimal


class FinanceSnapshot(BaseModel):
    act_number: int
    prepared_version: int
    inputs: OperatingInputs
    pnl: ActualPnl
    balance_after_operations: Decimal


def calculate_actual_finances(
    snapshot: ActOneSnapshot, confirmed: MarketingScenario, prepared_version: int
) -> FinanceSnapshot:
    forecast = calculate_marketing_forecast(snapshot, confirmed)
    campaign = confirmed.advertising
    marketing = forecast.marketing
    pnl = forecast.pnl
    inputs = OperatingInputs(
        clients_at_start=snapshot.clients,
        balance_at_start=snapshot.balance,
        metrics=snapshot.metrics,
        development_team_grades=snapshot.hired_development_team_grades,
        seo_team_grades=list(confirmed.seo_team_grades),
        advertising_grade=campaign.grade if campaign else None,
        advertising_roll=campaign.roll if campaign else None,
        advertising_clients=marketing.advertising_clients,
    )
    breakdown = ActualPnl(
        clients_at_start=snapshot.clients,
        retained=forecast.paying_clients.retained,
        viral=forecast.paying_clients.viral,
        new_paying=forecast.paying_clients.new_paying,
        clients_at_end=forecast.paying_clients.clients_at_end,
        seo_clients=marketing.seo_clients,
        advertising_clients=marketing.advertising_clients,
        arpc=pnl.arpc,
        unit_cogs=pnl.unit_cogs,
        gross_revenue=pnl.gross_revenue,
        total_cogs=pnl.total_cogs,
        advertising_budget=marketing.advertising_budget,
        marketing_payroll=marketing.marketing_payroll,
        development_payroll=forecast.development_payroll,
        support_payroll=forecast.support_payroll,
        business_costs=pnl.business_costs,
        operating_costs=pnl.operating_costs,
        operating_result=pnl.result,
        balance_at_start=snapshot.balance,
        balance_after_operations=pnl.balance_after_result,
    )
    return FinanceSnapshot(
        act_number=snapshot.act_number,
        prepared_version=prepared_version,
        inputs=inputs,
        pnl=breakdown,
        balance_after_operations=pnl.balance_after_result,
    )
