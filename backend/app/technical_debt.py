"""Infrastructure and technical debt assessment for an act."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.development_roster import development_teams
from app.development_work import read_work
from app.models import ActOneState

_BASE_INFRASTRUCTURE = (0, 3, 3, 4)
_TEAM_INFRASTRUCTURE = {
    (2, "middle"): 2,
    (2, "senior"): 3,
    (3, "senior"): 4,
}
_TEAM_DEBT = (
    {"junior": 2, "middle": 2, "senior": 1},
    {"junior": 2, "middle": 2, "senior": 1},
    {"junior": 1, "middle": 1, "senior": 0},
    {"junior": 1, "middle": 0, "senior": 0},
)
_RISK_THRESHOLDS = (4, 6, 8)
_RISK_CHECK_ACTS = (4, 6)


def calculate_debt(state: ActOneState, *, carried_debt: int = 0) -> dict:
    """Calculate a draft from the roster and the previous act's total debt."""
    work = read_work(state)
    level = state.infrastructure_level
    teams = []
    for team in development_teams(state):
        target = work["assignments"].get(team["team_id"])
        grade = team["grade"]
        infrastructure = 0
        debt = 0
        if target == "infrastructure":
            infrastructure = _TEAM_INFRASTRUCTURE.get((level, grade), 0)
        else:
            # The MVP also counts teams without an explicit assignment.
            debt = _TEAM_DEBT[level][grade]
        teams.append(
            {
                **team,
                "target": target,
                "infrastructure": infrastructure,
                "debt": debt,
            }
        )

    base_infrastructure = _BASE_INFRASTRUCTURE[level]
    team_infrastructure = sum(team["infrastructure"] for team in teams)
    infrastructure_bonus = work["infrastructure_bonus"]
    infrastructure = base_infrastructure + team_infrastructure + infrastructure_bonus
    generated_debt = sum(team["debt"] for team in teams)
    total_debt = carried_debt + generated_debt
    gap = max(0, total_debt - infrastructure)
    return {
        "infrastructure_level": level,
        "base_infrastructure": base_infrastructure,
        "team_infrastructure": team_infrastructure,
        "infrastructure_bonus": infrastructure_bonus,
        "infrastructure": infrastructure,
        "carried_debt": carried_debt,
        "generated_debt": generated_debt,
        "total_debt": total_debt,
        "gap": gap,
        "risk_level": sum(gap >= threshold for threshold in _RISK_THRESHOLDS),
        "risk_check_due": state.act_number in _RISK_CHECK_ACTS,
        "teams": teams,
    }


def read_debt_assessment(session: Session, state: ActOneState) -> dict:
    """Read the frozen assessment or calculate with the preceding act's total."""
    work = read_work(state)
    if work["assessment"] is not None:
        return work["assessment"]
    carried = 0
    if state.act_number > 1:
        previous = session.scalar(
            select(ActOneState.development_work).where(
                ActOneState.session_id == state.session_id,
                ActOneState.act_number == state.act_number - 1,
            )
        )
        if previous is not None and previous["assessment"] is not None:
            carried = previous["assessment"]["total_debt"]
    return calculate_debt(state, carried_debt=carried)


def apply_infrastructure_bonus(state: ActOneState) -> bool:
    """Consume the roll-eight bonus once on the locked active act."""
    if state.starting_roll != 8:
        raise HTTPException(status_code=409, detail="No starting infrastructure bonus")
    if not state.starting_bonus_available:
        return False
    work = read_work(state)
    work["infrastructure_bonus"] = 2
    state.development_work = work
    state.starting_bonus_available = False
    return True
