"""Development assignments within the current act."""

from uuid import UUID

from fastapi import HTTPException

from app.development_roster import development_teams
from app.development_work import read_work
from app.metric_tracks import METRIC_CODES
from app.models import ActOneState
from app.strategy_tracks import hiring_move_limit, infrastructure_cost

_MAX_INFRASTRUCTURE_LEVEL_BY_GRADE = {"junior": 1, "middle": 2, "senior": 3}


def infrastructure_assignment_cost(state: ActOneState, grade: str) -> int | None:
    """Return the tariff for an eligible team when the act has a tariff."""
    if state.infrastructure_level > _MAX_INFRASTRUCTURE_LEVEL_BY_GRADE.get(grade, 0):
        return None
    return infrastructure_cost(state.infrastructure_level, state.act_number)


def _check_can_change_team(work: dict, team_id: str) -> None:
    if any(entry["team_id"] == team_id for entry in work["experiments"]):
        raise HTTPException(
            status_code=409, detail="Development team already ran an experiment"
        )


def _check_infrastructure_grade(level: int, grade: str) -> None:
    if level > _MAX_INFRASTRUCTURE_LEVEL_BY_GRADE.get(grade, 0):
        raise HTTPException(
            status_code=409, detail="Development grade is too low for infrastructure"
        )


def _team_grade(state: ActOneState, team_id: str) -> str | None:
    for team in development_teams(state):
        if team["team_id"] == team_id:
            return team["grade"]
    return None


def assign_development(state: ActOneState, team_id: UUID, target: str | None) -> bool:
    """Set a team's assignment in the locked act and charge any tariff."""
    key = str(team_id)
    grade = _team_grade(state, key)
    if grade is None:
        raise HTTPException(status_code=409, detail="Development team not found")

    work = read_work(state)
    assignments = work["assignments"]
    if assignments.get(key) == target:
        return False
    _check_can_change_team(work, key)

    if target is None:
        del assignments[key]
    elif target == "infrastructure":
        cost = infrastructure_cost(state.infrastructure_level, state.act_number)
        if cost is None:
            raise HTTPException(
                status_code=409, detail="Infrastructure assignment unavailable"
            )
        _check_infrastructure_grade(state.infrastructure_level, grade)
        if state.action_points < cost:
            raise HTTPException(status_code=409, detail="Not enough action points")
        state.action_points -= cost
        assignments[key] = target
    else:
        if target not in METRIC_CODES:
            raise HTTPException(status_code=409, detail="Unknown development target")
        if target in assignments.values():
            raise HTTPException(status_code=409, detail="Metric already has a team")
        previous_metric = work["last_metrics"].get(key)
        moved = work["moved_teams"]
        if previous_metric not in (None, target) and key not in moved:
            if len(moved) >= hiring_move_limit(state.hiring_level):
                raise HTTPException(status_code=409, detail="Metric move limit reached")
            moved.append(key)
        work["last_metrics"][key] = target
        assignments[key] = target

    state.development_work = work
    return True


def check_infrastructure_upgrade(state: ActOneState, next_level: int) -> None:
    if infrastructure_cost(next_level, state.act_number) is None:
        return
    assignments = read_work(state)["assignments"]
    for team in development_teams(state):
        if assignments.get(team["team_id"]) == "infrastructure":
            _check_infrastructure_grade(next_level, team["grade"])


def check_development_replacement(
    state: ActOneState, team_id: UUID, new_grade: str
) -> None:
    key = str(team_id)
    if _team_grade(state, key) == new_grade:
        return
    work = read_work(state)
    _check_can_change_team(work, key)
    if work["assignments"].get(key) == "infrastructure":
        _check_infrastructure_grade(state.infrastructure_level, new_grade)


def detach_development_team(state: ActOneState, team_id: UUID) -> None:
    work = read_work(state)
    key = str(team_id)
    _check_can_change_team(work, key)
    assignment = work["assignments"].pop(key, None)
    last_metric = work["last_metrics"].pop(key, None)
    if assignment is not None or last_metric is not None:
        state.development_work = work
