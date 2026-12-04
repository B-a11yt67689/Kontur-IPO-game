import json
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.development_roster import development_teams
from app.development_work import read_work
from app.models import ActOneState
from app.product_experiments import run_experiment


def state_at(*grades: str, position: int = 1, roll: int = 7) -> ActOneState:
    return ActOneState(
        session_id=uuid4(),
        act_number=1,
        hired_development_team_grades=list(grades),
        process_level=1,
        retention_position=position,
        starting_roll=roll,
        starting_bonus_available=True,
    )


def assign_retention(state: ActOneState) -> None:
    work = read_work(state)
    work["assignments"] = {
        team["team_id"]: "retention" for team in development_teams(state)
    }
    state.development_work = work


@pytest.fixture
def die(monkeypatch: pytest.MonkeyPatch) -> Mock:
    die = Mock(return_value=11)
    monkeypatch.setattr("app.product_experiments.secrets.randbelow", die)
    return die


@pytest.mark.parametrize(
    ("grade", "threshold"), [("junior", 10), ("middle", 8), ("senior", 6)]
)
def test_experiment_threshold_and_record(grade: str, threshold: int, die: Mock):
    state = state_at(grade)
    team_id = UUID(development_teams(state)[0]["team_id"])
    assign_retention(state)
    original_work = state.development_work
    die.side_effect = [threshold - 2, threshold - 1]

    assert run_experiment(state, team_id)
    assert run_experiment(state, team_id)
    assert state.retention_position == 2
    assert original_work["experiments"] == []
    assert [call.args for call in die.call_args_list] == [(12,), (12,)]
    reloaded = state_at(grade)
    reloaded.development_work = json.loads(json.dumps(state.development_work))
    assert read_work(reloaded)["experiments"] == [
        {
            "team_id": str(team_id),
            "metric": "retention",
            "grade": grade,
            "roll": threshold - 1,
            "threshold": threshold,
            "success": False,
            "previous_position": 1,
            "position": 1,
            "bonus": False,
        },
        {
            "team_id": str(team_id),
            "metric": "retention",
            "grade": grade,
            "roll": threshold,
            "threshold": threshold,
            "success": True,
            "previous_position": 1,
            "position": 2,
            "bonus": False,
        },
    ]


def test_regular_quota_is_per_team_and_depends_on_grade(die: Mock):
    state = state_at("junior", "middle")
    junior, middle = (UUID(team["team_id"]) for team in development_teams(state))
    assign_retention(state)
    die.return_value = 0

    for team_id, limit in [(junior, 3), (middle, 4)]:
        for _ in range(limit):
            assert run_experiment(state, team_id)
        with pytest.raises(HTTPException, match="quota") as error:
            run_experiment(state, team_id)
        assert error.value.status_code == 409
    assert die.call_count == 7
    assert state.retention_position == 1


@pytest.mark.parametrize("bonus", [False, True])
@pytest.mark.parametrize("target", [None, "infrastructure", "unknown"])
def test_invalid_assignment_preserves_work_and_bonus(
    bonus: bool, target: str | None, die: Mock
):
    state = state_at("junior")
    team_id = UUID(development_teams(state)[0]["team_id"])
    if target is not None:
        work = read_work(state)
        work["assignments"][str(team_id)] = target
        state.development_work = work
    original_work = state.development_work

    with pytest.raises(HTTPException, match="product metric") as error:
        run_experiment(state, team_id, bonus=bonus)
    assert error.value.status_code == 409
    assert state.development_work is original_work
    assert state.starting_bonus_available
    die.assert_not_called()


def test_experiment_requires_a_current_roster_team(die: Mock):
    state = state_at("junior")
    team_id = uuid4()
    work = read_work(state)
    work["assignments"][str(team_id)] = "retention"
    state.development_work = work

    with pytest.raises(HTTPException, match="Development team not found"):
        run_experiment(state, team_id, bonus=True)
    assert state.starting_bonus_available
    die.assert_not_called()


@pytest.mark.parametrize("bonus", [False, True])
def test_experiment_rejects_position_20_before_rolling(bonus: bool, die: Mock):
    state = state_at("junior", position=19)
    team_id = UUID(development_teams(state)[0]["team_id"])
    assign_retention(state)
    assert run_experiment(state, team_id)
    assert state.retention_position == 20
    original_work = state.development_work

    with pytest.raises(HTTPException, match="maximum position") as error:
        run_experiment(state, team_id, bonus=bonus)
    assert error.value.status_code == 409
    assert state.starting_bonus_available
    assert state.development_work is original_work
    die.assert_called_once_with(12)


def test_bonus_is_one_additional_roll_and_works_beyond_regular_quota(die: Mock):
    state = state_at("junior")
    team_id = UUID(development_teams(state)[0]["team_id"])
    assign_retention(state)

    for _ in range(3):
        assert run_experiment(state, team_id)
    die.return_value = 0
    assert run_experiment(state, team_id, bonus=True)
    assert not state.starting_bonus_available
    assert not run_experiment(state, team_id, bonus=True)
    last_roll = read_work(state)["experiments"][-1]
    assert last_roll["bonus"]
    assert not last_roll["success"]
    assert state.retention_position == 4
    assert die.call_count == 4


def test_bonus_used_before_regular_rolls_does_not_reduce_quota(die: Mock):
    state = state_at("junior")
    team_id = UUID(development_teams(state)[0]["team_id"])
    assign_retention(state)

    assert run_experiment(state, team_id, bonus=True)
    for _ in range(3):
        assert run_experiment(state, team_id)
    assert state.retention_position == 5
    assert die.call_count == 4


def test_other_deferred_starting_bonus_cannot_be_used_for_experiment(die: Mock):
    state = state_at("junior", roll=8)
    team_id = UUID(development_teams(state)[0]["team_id"])
    assign_retention(state)
    with pytest.raises(HTTPException, match="No starting experiment bonus"):
        run_experiment(state, team_id, bonus=True)
    assert state.starting_bonus_available
    die.assert_not_called()
