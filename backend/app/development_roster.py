"""Act development teams and their persistent assignment identifiers."""

from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import HTTPException

from app.models import ActOneState
from app.strategy_tracks import grade_limits


def _team_ids(state: ActOneState) -> list[str]:
    if state.development_team_ids is not None:
        return state.development_team_ids

    # Derive identifiers for older rows until their first roster change.
    prefix = f"urn:ipo:development-team:{state.session_id}:{state.act_number}"
    return [
        str(uuid5(NAMESPACE_URL, f"{prefix}:{index}"))
        for index in range(len(state.hired_development_team_grades))
    ]


def development_teams(state: ActOneState) -> list[dict[str, str]]:
    return [
        {"team_id": team_id, "grade": grade}
        for team_id, grade in zip(
            _team_ids(state), state.hired_development_team_grades, strict=True
        )
    ]


def change_development_team(
    state: ActOneState,
    operation: Literal["hire", "replace", "dismiss"],
    grade: str | None,
    team_id: UUID | None,
) -> bool:
    """Apply one roster change to the locked act, returning whether it changed."""
    grades = list(state.hired_development_team_grades)
    team_ids = list(_team_ids(state))

    if operation == "hire":
        if len(grades) >= state.hiring_capacity:
            raise HTTPException(status_code=409, detail="Development capacity reached")
        index = len(grades)
    else:
        try:
            index = team_ids.index(str(team_id))
        except ValueError:
            raise HTTPException(
                status_code=409, detail="Development team not found"
            ) from None

    if operation == "dismiss":
        del grades[index]
        del team_ids[index]
    else:
        if operation == "replace" and grades[index] == grade:
            return False
        limits = grade_limits(state.reputation_level)
        if grade is None or grade not in limits or limits[grade] == 0:
            raise HTTPException(status_code=409, detail="Development grade unavailable")
        limit = limits[grade]
        if limit is not None and grades.count(grade) >= limit:
            raise HTTPException(
                status_code=409, detail="Development grade limit reached"
            )

        if operation == "hire":
            team_ids.append(str(uuid4()))
            grades.append(grade)
        else:
            grades[index] = grade

    state.hired_development_team_grades = grades
    state.development_team_ids = team_ids
    return True
