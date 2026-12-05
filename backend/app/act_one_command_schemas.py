"""Public contracts for first-act commands and the saved result."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from app.act_finances import ActualPnl
from app.loan_ledger import LoanView
from app.marketing_teams import MarketingGrade
from app.valuation import Valuation

ActOneAction = Literal[
    "upgrade_hiring",
    "apply_metric_bonus",
    "confirm_marketing",
    "prepare_finances",
    "take_loan",
    "repay_loan",
    "close_act",
    "upgrade_strategy",
    "hire_development",
    "replace_development",
    "dismiss_development",
    "set_marketing_team",
    "assign_development",
    "run_experiment",
    "use_experiment_bonus",
    "use_infrastructure_bonus",
]
ActOneCommandPhase = Literal[
    "act_one", "act_one_finance", "act_one_completed", "act_one_bankrupt"
]
AdvertisingClients = Annotated[int, Field(strict=True, ge=0, le=3000)]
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
    hire_seo: StrictBool | None = None
    advertising_clients: AdvertisingClients | None = None


class PrepareFinancesCommand(CommandPayload):
    action: Literal["prepare_finances"]


class TakeLoanCommand(CommandPayload):
    action: Literal["take_loan"]


class RepayLoanCommand(CommandPayload):
    action: Literal["repay_loan"]
    loan_id: UUID
    use_interest_free_bonus: StrictBool


class CloseActCommand(CommandPayload):
    action: Literal["close_act"]


class UpgradeStrategyCommand(CommandPayload):
    action: Literal["upgrade_strategy"]
    track: Literal["reputation", "process", "advertising", "infrastructure"]


class HireDevelopmentCommand(CommandPayload):
    action: Literal["hire_development"]
    grade: MarketingGrade


class ReplaceDevelopmentCommand(CommandPayload):
    action: Literal["replace_development"]
    team_id: UUID
    grade: MarketingGrade


class DismissDevelopmentCommand(CommandPayload):
    action: Literal["dismiss_development"]
    team_id: UUID


class SetMarketingTeamCommand(CommandPayload):
    action: Literal["set_marketing_team"]
    direction: Literal["seo", "advertising"]
    grade: MarketingGrade | None


class AssignDevelopmentCommand(CommandPayload):
    action: Literal["assign_development"]
    team_id: UUID
    target: (
        Literal[
            "orders_per_client",
            "average_price",
            "payment_conversion",
            "retention",
            "virality",
            "infrastructure",
        ]
        | None
    )


class RunExperimentCommand(CommandPayload):
    action: Literal["run_experiment"]
    team_id: UUID


class UseExperimentBonusCommand(CommandPayload):
    action: Literal["use_experiment_bonus"]
    team_id: UUID


class UseInfrastructureBonusCommand(CommandPayload):
    action: Literal["use_infrastructure_bonus"]


ActOneCommand = (
    UpgradeHiringCommand
    | ApplyMetricBonusCommand
    | ConfirmMarketingCommand
    | PrepareFinancesCommand
    | TakeLoanCommand
    | RepayLoanCommand
    | CloseActCommand
    | UpgradeStrategyCommand
    | HireDevelopmentCommand
    | ReplaceDevelopmentCommand
    | DismissDevelopmentCommand
    | SetMarketingTeamCommand
    | AssignDevelopmentCommand
    | RunExperimentCommand
    | UseExperimentBonusCommand
    | UseInfrastructureBonusCommand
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


class FinancialActOneResult(ActOneResult):
    pnl: ActualPnl
    balance_after_operations: MoneyString
    loan_proceeds: MoneyString
    loan_repayments: MoneyString
    loans: list[LoanView]
    valuation: Valuation


SavedActOneResult = FinancialActOneResult | ActOneResult
