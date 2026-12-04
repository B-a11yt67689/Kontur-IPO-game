from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.development_roster import development_teams
from app.development_work import read_work
from app.models import ActOneState
from app.technical_debt import apply_infrastructure_bonus, calculate_debt


def _state(
    act: int,
    level: int,
    grades: list[str],
    *,
    roll: int = 8,
) -> ActOneState:
    return ActOneState(
        session_id=uuid4(),
        act_number=act,
        infrastructure_level=level,
        hired_development_team_grades=grades,
        starting_roll=roll,
        starting_bonus_available=True,
    )


def _assign(state: ActOneState, assignments: dict[str, str]) -> None:
    work = read_work(state)
    work["assignments"] = assignments
    state.development_work = work


@pytest.mark.parametrize(
    ("level", "base", "debt_by_grade"),
    [(0, 0, [2, 2, 1]), (1, 3, [2, 2, 1]), (2, 3, [1, 1, 0]), (3, 4, [1, 0, 0])],
)
def test_base_and_generated_debt_by_level(level, base, debt_by_grade):
    state = _state(1, level, ["junior", "middle", "senior"])
    ids = [team["team_id"] for team in development_teams(state)]
    targets = ["virality", "retention", "average_price"]
    _assign(state, dict(zip(ids, targets, strict=True)))

    debt = calculate_debt(state)

    assert debt["base_infrastructure"] == debt["infrastructure"] == base
    assert debt["generated_debt"] == debt["total_debt"] == sum(debt_by_grade)
    assert [team["team_id"] for team in debt["teams"]] == ids
    assert [team["debt"] for team in debt["teams"]] == debt_by_grade
    assert [team["infrastructure"] for team in debt["teams"]] == [0, 0, 0]


@pytest.mark.parametrize(
    ("level", "grades", "expected"),
    [
        (1, ["junior"], [0]),
        (2, ["middle", "senior"], [2, 3]),
        (3, ["senior"], [4]),
    ],
)
def test_contributions_from_teams_assigned_to_infrastructure(level, grades, expected):
    state = _state(3, level, grades)
    _assign(
        state, {team["team_id"]: "infrastructure" for team in development_teams(state)}
    )

    debt = calculate_debt(state)

    assert [team["infrastructure"] for team in debt["teams"]] == expected
    assert debt["team_infrastructure"] == sum(expected)
    assert debt["infrastructure"] == debt["base_infrastructure"] + sum(expected)
    assert debt["generated_debt"] == 0


def test_second_act_carries_only_previous_total_debt_and_recalculates_on_read():
    first = _state(1, 1, ["junior", "middle", "senior"])
    teams = development_teams(first)
    _assign(
        first,
        {
            teams[0]["team_id"]: "virality",
            teams[1]["team_id"]: "retention",
            teams[2]["team_id"]: "average_price",
        },
    )
    first_debt = calculate_debt(first)
    assert first_debt["total_debt"] == 5
    assert first_debt["infrastructure"] == 3
    assert first_debt["gap"] == 2

    second = _state(2, 2, ["junior", "middle", "senior"])
    second.session_id = first.session_id
    second.development_team_ids = [team["team_id"] for team in teams]
    _assign(
        second,
        {
            teams[0]["team_id"]: "virality",
            teams[1]["team_id"]: "infrastructure",
            teams[2]["team_id"]: "average_price",
        },
    )
    second_debt = calculate_debt(second, carried_debt=first_debt["total_debt"])

    assert second_debt["carried_debt"] == 5
    assert second_debt["generated_debt"] == 1
    assert second_debt["total_debt"] == 6
    assert second_debt["infrastructure"] == 5
    assert second_debt["gap"] == 1
    assert calculate_debt(second, carried_debt=5) == second_debt
    assert second.development_work["assessment"] is None


def test_unassigned_team_generates_debt_without_creating_work_on_older_rows():
    state = _state(1, 1, ["junior"])

    debt = calculate_debt(state)

    assert debt["teams"] == [
        {
            **development_teams(state)[0],
            "target": None,
            "infrastructure": 0,
            "debt": 2,
        }
    ]
    assert debt["generated_debt"] == 2
    assert debt["gap"] == 0
    assert state.development_work is None


@pytest.mark.parametrize(
    ("gap", "level"), [(3, 0), (4, 1), (5, 1), (6, 2), (7, 2), (8, 3)]
)
@pytest.mark.parametrize(("act", "due"), [(3, False), (4, True), (6, True), (7, False)])
def test_inclusive_risk_thresholds_and_calendar(gap, level, act, due):
    debt = calculate_debt(_state(act, 0, []), carried_debt=gap)
    assert debt["risk_level"] == level
    assert debt["risk_check_due"] is due


def test_starting_card_crosses_risk_threshold_only_once_and_only_in_own_act():
    active = _state(4, 1, [])
    other = _state(4, 1, [])
    before = calculate_debt(active, carried_debt=7)
    assert before["risk_check_due"]
    assert before["gap"] == 4
    assert before["risk_level"] == 1

    assert apply_infrastructure_bonus(active)
    assert not apply_infrastructure_bonus(active)
    assert not active.starting_bonus_available
    assert other.starting_bonus_available

    after = calculate_debt(active, carried_debt=7)
    assert after["infrastructure_bonus"] == 2
    assert after["infrastructure"] == 5
    assert after["total_debt"] == 7
    assert after["gap"] == 2
    assert after["risk_level"] == 0
    assert calculate_debt(other, carried_debt=7) == before

    next_act = _state(5, 1, [])
    next_act.session_id = active.session_id
    next_act.starting_bonus_available = active.starting_bonus_available
    assert calculate_debt(next_act, carried_debt=7)["infrastructure_bonus"] == 0
    assert not apply_infrastructure_bonus(next_act)


def test_other_card_remains_available_after_rejected_activation():
    state = _state(4, 0, [], roll=7)

    with pytest.raises(HTTPException) as exc:
        apply_infrastructure_bonus(state)

    assert exc.value.status_code == 409
    assert state.starting_bonus_available
    assert state.development_work is None
