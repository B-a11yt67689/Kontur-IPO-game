"""Pure marketing scenario previews before payment conversion."""

from dataclasses import dataclass
from decimal import Decimal

from app.advertising_budget import calculate_advertising_budget
from app.advertising_price import calculate_advertising_price
from app.marketing_payroll import calculate_marketing_payroll
from app.marketing_teams import (
    MarketingGrade,
    validate_marketing_grade,
    validate_marketing_team_grades,
)
from app.seo_traffic import calculate_seo_clients


@dataclass(frozen=True)
class AdvertisingCampaign:
    grade: MarketingGrade
    roll: int
    advertising_clients: int

    def __post_init__(self) -> None:
        validate_marketing_grade(self.grade)
        if isinstance(self.roll, bool) or not isinstance(self.roll, int):
            raise TypeError("roll must be an integer")
        if not 1 <= self.roll <= 20:
            raise ValueError("roll must be between 1 and 20")
        if isinstance(self.advertising_clients, bool) or not isinstance(
            self.advertising_clients, int
        ):
            raise TypeError("advertising_clients must be an integer")
        if self.advertising_clients < 0:
            raise ValueError("advertising_clients must be nonnegative")


@dataclass(frozen=True)
class MarketingScenario:
    seo_team_grades: list[str] | tuple[str, ...]
    advertising: AdvertisingCampaign | None = None

    def __post_init__(self) -> None:
        grades = validate_marketing_team_grades(self.seo_team_grades)
        object.__setattr__(self, "seo_team_grades", grades)
        if self.advertising is not None and not isinstance(
            self.advertising, AdvertisingCampaign
        ):
            raise TypeError("advertising must be AdvertisingCampaign or None")


@dataclass(frozen=True)
class MarketingResult:
    seo_clients: int
    advertising_clients: int
    advertising_budget: Decimal
    marketing_payroll: Decimal


def calculate_marketing_scenario(
    act_number: int, scenario: MarketingScenario
) -> MarketingResult:
    """Compose traffic, acquisition cost and payroll for one hypothetical act."""
    if isinstance(act_number, bool) or not isinstance(act_number, int):
        raise TypeError("act_number must be an integer")
    if not 1 <= act_number <= 7:
        raise ValueError("act_number must be between 1 and 7")
    if not isinstance(scenario, MarketingScenario):
        raise TypeError("scenario must be MarketingScenario")

    seo_clients = calculate_seo_clients(scenario.seo_team_grades)
    team_grades = tuple(scenario.seo_team_grades)
    advertising_clients = 0
    advertising_budget = Decimal(0)
    if scenario.advertising is not None:
        campaign = scenario.advertising
        price = calculate_advertising_price(act_number, campaign.grade, campaign.roll)
        advertising_clients = campaign.advertising_clients
        advertising_budget = calculate_advertising_budget(price, advertising_clients)
        team_grades += (campaign.grade,)

    return MarketingResult(
        seo_clients=seo_clients,
        advertising_clients=advertising_clients,
        advertising_budget=advertising_budget,
        marketing_payroll=calculate_marketing_payroll(team_grades),
    )
