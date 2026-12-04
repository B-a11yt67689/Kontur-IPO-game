"""Strategy costs and effects from the Holst product and infrastructure tracks."""

from typing import TYPE_CHECKING

from fastapi import HTTPException

if TYPE_CHECKING:
    from app.models import ActOneState


FIRST_HIRING_UPGRADE_COST = 30
_HIRING = (
    # Cost, maximum teams, moves between metrics, start-of-act bonus.
    (0, 2, 0, 0),
    (FIRST_HIRING_UPGRADE_COST, 3, 0, 0),
    (30, 4, 0, 0),
    (40, 5, 0, 0),
    (40, 5, 1, 0),
    (40, 6, 1, 10),
    (40, 6, 2, 10),
    (40, 7, 2, 20),
    (40, 7, 2, 20),
    (40, 8, 2, 30),
)
_REPUTATION = (
    # Cost, Middle limit, Senior limit, virality steps earned on entry.
    (0, 0, 0, 0),
    (50, 1, 0, 0),
    (50, 2, 0, 0),
    (60, None, 0, 0),
    (70, None, 1, 1),
    (60, None, 2, 0),
    (50, None, 3, 0),
    (40, None, 4, 1),
    (40, None, 5, 0),
    (40, None, 5, 1),
)
_PROCESS = (
    # Cost, Junior quota, Middle/Senior quota, minimum hiring level.
    (0, 3, 3, 0),
    (40, 3, 4, 0),
    (40, 4, 4, 0),
    (40, 4, 5, 0),
    (50, 5, 5, 6),
    (50, 5, 6, 6),
    (50, 6, 6, 6),
)
_ADVERTISING = (
    # Cost, traffic limit, required marketing team grade.
    (0, 750, None),
    (10, 960, None),
    (20, 1140, None),
    (20, 1320, None),
    (20, 1500, None),
    (20, 1800, None),
    (20, 2100, None),
    (30, 2700, "senior"),
    (30, 3000, "senior"),
)
_INFRASTRUCTURE_COSTS = (
    (50, 50, 60, 70, 70, 100),
    (50, 50, 60, 70, 80, 80),
    (50, 50, 60, 70, 80, 80),
)
_INFRASTRUCTURE_FOR_ADVERTISING = {"junior": 0, "middle": 2, "senior": 3}


def hiring_capacity(level: int) -> int:
    return _HIRING[level][1]


def hiring_move_limit(level: int) -> int:
    return _HIRING[level][2]


def hiring_starting_bonus(level: int) -> int:
    return _HIRING[level][3]


def grade_limits(level: int) -> dict[str, int | None]:
    _, middle, senior, _ = _REPUTATION[level]
    return {"junior": None, "middle": middle, "senior": senior}


def experiment_limits(level: int) -> dict[str, int]:
    _, junior, advanced, _ = _PROCESS[level]
    return {"junior": junior, "middle": advanced, "senior": advanced}


def advertising_limit(level: int) -> int:
    return _ADVERTISING[level][1]


def advertising_required_grade(level: int) -> str | None:
    return _ADVERTISING[level][2]


def infrastructure_required(grade: str) -> int:
    return _INFRASTRUCTURE_FOR_ADVERTISING[grade]


def infrastructure_cost(level: int, act_number: int) -> int | None:
    if not 1 <= level <= len(_INFRASTRUCTURE_COSTS):
        return None
    costs = _INFRASTRUCTURE_COSTS[level - 1]
    if not 1 <= act_number <= len(costs):
        return None
    return costs[act_number - 1]


def _next_upgrade(state: "ActOneState", track: str) -> dict | None:
    level = getattr(state, f"{track}_level") + 1
    prerequisite = None
    satisfied = True
    if track == "infrastructure":
        cost = infrastructure_cost(level, state.act_number)
        if cost is None:
            return None
    else:
        rows = {
            "hiring": _HIRING,
            "reputation": _REPUTATION,
            "process": _PROCESS,
            "advertising": _ADVERTISING,
        }[track]
        if level >= len(rows):
            return None
        cost = rows[level][0]
        if track == "process" and (hiring_level := _PROCESS[level][3]):
            prerequisite = {"hiring_level": hiring_level}
            satisfied = state.hiring_level >= hiring_level
        if track == "advertising" and (grade := advertising_required_grade(level)):
            prerequisite = {"marketing_grade": grade}
            satisfied = grade in (state.marketing_roster or {}).values()
    return {
        "level": level,
        "cost": cost,
        "prerequisite": prerequisite,
        "prerequisite_met": satisfied,
        "available": (
            state.completed_at is None and satisfied and state.action_points >= cost
        ),
    }


def track_snapshot(state: "ActOneState") -> dict:
    """Describe current track effects and the next step for the current act."""
    return {
        "hiring": {
            "level": state.hiring_level,
            "capacity": hiring_capacity(state.hiring_level),
            "move_limit": hiring_move_limit(state.hiring_level),
            "starting_bonus": hiring_starting_bonus(state.hiring_level),
            "next": _next_upgrade(state, "hiring"),
        },
        "reputation": {
            "level": state.reputation_level,
            "grade_limits": grade_limits(state.reputation_level),
            "next": _next_upgrade(state, "reputation"),
        },
        "process": {
            "level": state.process_level,
            "experiment_limits": experiment_limits(state.process_level),
            "next": _next_upgrade(state, "process"),
        },
        "advertising": {
            "level": state.advertising_level,
            "traffic_limit": advertising_limit(state.advertising_level),
            "next": _next_upgrade(state, "advertising"),
        },
        "infrastructure": {
            "level": state.infrastructure_level,
            "marketing_grade_min_levels": _INFRASTRUCTURE_FOR_ADVERTISING.copy(),
            "next": _next_upgrade(state, "infrastructure"),
        },
    }


def _pay_for_upgrade(state: "ActOneState", track: str) -> int:
    if state.completed_at is not None:
        raise HTTPException(status_code=409, detail="Act is already closed")
    upgrade = _next_upgrade(state, track)
    if upgrade is None:
        raise HTTPException(status_code=409, detail="Strategy upgrade unavailable")
    if not upgrade["prerequisite_met"]:
        raise HTTPException(status_code=409, detail="Strategy prerequisite not met")
    if not upgrade["available"]:
        raise HTTPException(status_code=409, detail="Not enough action points")
    state.action_points -= upgrade["cost"]
    return upgrade["level"]


def upgrade_hiring_track(state: "ActOneState") -> bool:
    state.hiring_level = _pay_for_upgrade(state, "hiring")
    state.hiring_capacity = hiring_capacity(state.hiring_level)
    return True


def upgrade_track(state: "ActOneState", track: str) -> bool:
    """Apply the next strategy step to the state held by the command lock."""
    if track not in {"reputation", "process", "advertising", "infrastructure"}:
        raise ValueError(f"unknown strategy track: {track!r}")
    level = _pay_for_upgrade(state, track)
    setattr(state, f"{track}_level", level)
    if track == "reputation":
        state.virality_position = min(
            20, state.virality_position + _REPUTATION[level][3]
        )
    if track == "process":
        state.experiments_per_development_team = experiment_limits(level)["junior"]
    return True
