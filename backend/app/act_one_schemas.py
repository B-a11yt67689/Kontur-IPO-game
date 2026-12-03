"""Commands and snapshots for the persisted first act."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.marketing_teams import MarketingGrade
from app.starting_bonus import BonusCode


class EmptyActOneCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartingBonusSnapshot(BaseModel):
    roll: int
    code: BonusCode
    description: str
    available: bool


class MetricSnapshot(BaseModel):
    position: Annotated[int, Field(strict=True, ge=1, le=20)]
    value: Decimal


class ProductMetricsSnapshot(BaseModel):
    orders_per_client: MetricSnapshot
    average_price: MetricSnapshot
    payment_conversion: MetricSnapshot
    retention: MetricSnapshot
    virality: MetricSnapshot


class ActOneSnapshot(BaseModel):
    session_id: UUID
    act_number: Literal[1] = 1
    status: Literal["act_one"] = "act_one"
    started_at: AwareDatetime
    balance: Decimal
    clients: int
    action_points: int
    hiring_level: int
    hiring_capacity: int
    hired_development_team_grades: list[str]
    experiments_per_development_team: int
    starting_bonus: StartingBonusSnapshot
    metrics: ProductMetricsSnapshot


NonnegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class PnlPreviewInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    average_price: NonnegativeDecimal = Field(
        default_factory=Decimal,
        description="Defaults to the session's current average price.",
    )
    orders_per_client: NonnegativeDecimal = Field(
        default_factory=Decimal,
        description="Defaults to the session's current orders per client.",
    )
    clients: Annotated[int, Field(strict=True, ge=0)]
    advertising_budget: NonnegativeDecimal
    marketing_payroll: NonnegativeDecimal
    development_payroll: NonnegativeDecimal = Field(default_factory=Decimal)
    support_payroll: NonnegativeDecimal = Field(default_factory=Decimal)


class PnlPreviewResult(BaseModel):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)

    arpc: Decimal
    gross_revenue: Decimal
    unit_cogs: Decimal
    total_cogs: Decimal
    business_costs: Decimal
    operating_costs: Decimal
    result: Decimal
    balance_after_result: Decimal


class AdvertisingCampaignInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grade: MarketingGrade
    roll: Annotated[int, Field(strict=True, ge=1, le=20)]
    advertising_clients: Annotated[int, Field(strict=True, ge=0)]


class MarketingPreviewInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seo_team_grades: Annotated[list[MarketingGrade], Field(strict=True)]
    advertising: AdvertisingCampaignInputs | None = None


class MarketingResultSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)

    seo_clients: int
    advertising_clients: int
    advertising_budget: Decimal
    marketing_payroll: Decimal


class PayingClientsResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    retained: int
    viral: int
    new_paying: int
    clients_at_end: int


class MarketingPreviewResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    marketing: MarketingResultSchema
    paying_clients: PayingClientsResult
    pnl: PnlPreviewResult
