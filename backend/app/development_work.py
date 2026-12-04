"""Stored work performed by a development roster during one act."""

from copy import deepcopy

from app.models import ActOneState


def read_work(state: ActOneState) -> dict:
    """Return an independent copy so a rejected action cannot mutate saved JSON."""
    if state.development_work is not None:
        return deepcopy(state.development_work)
    return {
        "assignments": {},
        "last_metrics": {},
        "moved_teams": [],
        "experiments": [],
        "infrastructure_bonus": 0,
        "assessment": None,
    }
