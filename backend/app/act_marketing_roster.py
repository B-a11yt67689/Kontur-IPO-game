"""Action-point purchases and persisted marketing teams for an act."""

from fastapi import HTTPException

from app.marketing_scenario import AdvertisingCampaign, MarketingScenario
from app.marketing_teams import MarketingGrade, validate_marketing_grade
from app.models import ActOneState
from app.strategy_tracks import (
    advertising_required_grade,
    grade_limits,
    infrastructure_required,
)

MARKETING_HIRE_COSTS: dict[str, dict[MarketingGrade, int]] = {
    "seo": {"junior": 20, "middle": 90, "senior": 100},
    "advertising": {"junior": 40, "middle": 80, "senior": 100},
}


def marketing_roster(state: ActOneState) -> dict[str, str]:
    """Copy the saved roster, interpreting earlier confirmed hires as Junior."""
    if state.marketing_roster is not None:
        return state.marketing_roster.copy()
    decision = state.marketing_decision
    roster: dict[str, str] = {}
    if decision is not None:
        if decision["hire_seo"]:
            roster["seo"] = "junior"
        if decision["advertising_clients"] is not None:
            roster["advertising"] = "junior"
    return roster


def confirmed_marketing_scenario(state: ActOneState) -> MarketingScenario | None:
    """Use the saved roster and server roll to reconstruct the campaign."""
    decision = state.marketing_decision
    if decision is None:
        return None
    roster = marketing_roster(state)
    campaign = None
    if decision["advertising_clients"] is not None:
        campaign = AdvertisingCampaign(
            grade=roster["advertising"],
            roll=decision["advertising_roll"],
            advertising_clients=decision["advertising_clients"],
        )
    return MarketingScenario((roster["seo"],) if "seo" in roster else (), campaign)


def change_marketing_team(
    state: ActOneState, direction: str, grade_or_none: str | None
) -> bool:
    """Buy or dismiss the team for one direction before marketing confirmation."""
    if state.marketing_decision is not None:
        raise HTTPException(status_code=409, detail="Marketing already confirmed")
    if direction not in MARKETING_HIRE_COSTS:
        raise HTTPException(status_code=409, detail="Unknown marketing direction")

    roster = marketing_roster(state)
    if roster.get(direction) == grade_or_none:
        return False

    cost = 0
    if grade_or_none is None:
        del roster[direction]
    else:
        grade = validate_marketing_grade(grade_or_none)
        roster[direction] = grade
        limit = grade_limits(state.reputation_level)[grade]
        if limit is not None and list(roster.values()).count(grade) > limit:
            raise HTTPException(
                status_code=409, detail="Marketing grade limit exceeded"
            )
        if (
            direction == "advertising"
            and state.infrastructure_level < infrastructure_required(grade)
        ):
            raise HTTPException(
                status_code=409, detail="Insufficient infrastructure for advertising"
            )
        cost = MARKETING_HIRE_COSTS[direction][grade]

    required_grade = advertising_required_grade(state.advertising_level)
    if required_grade is not None and required_grade not in roster.values():
        raise HTTPException(
            status_code=409,
            detail=(
                f"Advertising level requires a {required_grade.title()} marketing team"
            ),
        )
    if state.action_points < cost:
        raise HTTPException(status_code=409, detail="Not enough action points")

    state.action_points -= cost
    state.marketing_roster = roster
    return True
