"""Roll and record product experiments for the development teams of one act."""

import secrets
from uuid import UUID

from fastapi import HTTPException

from app.development_roster import development_teams
from app.development_work import read_work
from app.metric_tracks import METRIC_CODES
from app.models import ActOneState
from app.starting_bonus import resolve_starting_roll
from app.strategy_tracks import experiment_limits

_SUCCESS_THRESHOLDS = {"junior": 10, "middle": 8, "senior": 6}


def run_experiment(state: ActOneState, team_id: UUID, *, bonus: bool = False) -> bool:
    """Run one experiment on the act state held by the command lock."""
    if bonus:
        if resolve_starting_roll(state.starting_roll).code != "experiment":
            raise HTTPException(status_code=409, detail="No starting experiment bonus")
        if not state.starting_bonus_available:
            return False

    team_key = str(team_id)
    grade = next(
        (
            team["grade"]
            for team in development_teams(state)
            if team["team_id"] == team_key
        ),
        None,
    )
    if grade is None:
        raise HTTPException(status_code=409, detail="Development team not found")
    work = read_work(state)
    metric = work["assignments"].get(team_key)
    if metric not in METRIC_CODES:
        raise HTTPException(
            status_code=409, detail="Development team needs a product metric assignment"
        )
    position_field = f"{metric}_position"
    previous_position = getattr(state, position_field)
    if previous_position == 20:
        raise HTTPException(status_code=409, detail="Metric at maximum position")
    history = work["experiments"]
    if not bonus:
        used = sum(
            record["team_id"] == team_key and not record["bonus"] for record in history
        )
        if used >= experiment_limits(state.process_level)[grade]:
            raise HTTPException(status_code=409, detail="Experiment quota exhausted")

    threshold = _SUCCESS_THRESHOLDS[grade]
    roll = secrets.randbelow(12) + 1
    success = roll >= threshold
    position = previous_position + int(success)
    history.append(
        {
            "team_id": team_key,
            "metric": metric,
            "grade": grade,
            "roll": roll,
            "threshold": threshold,
            "success": success,
            "previous_position": previous_position,
            "position": position,
            "bonus": bonus,
        }
    )
    setattr(state, position_field, position)
    state.development_work = work
    if bonus:
        state.starting_bonus_available = False
    return True
