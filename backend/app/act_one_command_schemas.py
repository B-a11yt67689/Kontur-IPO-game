"""Public contracts for first-act commands and the saved result."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

ActOneAction = Literal[
    "upgrade_hiring", "apply_metric_bonus", "confirm_marketing", "close_act"
]
ActOneCommandPhase = Literal["act_one", "act_one_completed"]
AdvertisingClients = Annotated[int, Field(strict=True, ge=0, le=750)]
MoneyString = Annotated[str, Field(pattern=r"^-?\d+(\.\d+)?$")]


class CommandPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: UUID
    expected_version: Annotated[int, Field(strict=True, ge=1)]


class UpgradeHiringCommand(CommandPayload):
    action: Literal["upgrade_hiring"]


class ApplyMetricBonusCommand(CommandPayload):
    action: Literal["apply_metric_bonus"]


class ConfirmMarketingCommand(CommandPayload):
    action: Literal["confirm_marketing"]
    hire_seo: StrictBool
    advertising_clients: AdvertisingClients | None = None


class CloseActCommand(CommandPayload):
    action: Literal["close_act"]


ActOneCommand = (
    UpgradeHiringCommand
    | ApplyMetricBonusCommand
    | ConfirmMarketingCommand
    | CloseActCommand
)


class ActOneCommandResponse(BaseModel):
    command_id: UUID
    action: ActOneAction
    applied: bool
    version: int
    phase: ActOneCommandPhase


class ConflictResponse(BaseModel):
    code: str
    detail: str


class CommandVersionConflictResponse(ConflictResponse):
    current_version: int


class ActOneResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    act_number: Literal[1] = 1
    status: Literal["completed", "bankrupt"]
    completed_at: AwareDatetime
    clients_at_end: Annotated[int, Field(ge=0)]
    gross_revenue: MoneyString
    advertising_budget: MoneyString
    total_cogs: MoneyString
    operating_costs: MoneyString
    operating_result: MoneyString
    balance_at_start: MoneyString
    balance_at_end: MoneyString
