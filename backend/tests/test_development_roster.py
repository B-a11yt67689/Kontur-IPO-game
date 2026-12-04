from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.development_payroll import calculate_development_payroll
from app.development_roster import change_development_team, development_teams
from app.models import ActOneState


@pytest.fixture
def legacy_state() -> ActOneState:
    state = ActOneState(
        session_id=uuid4(),
        act_number=1,
        hiring_capacity=2,
        hired_development_team_grades=["junior", "junior"],
    )
    state.reputation_level = 0
    state.development_team_ids = None
    return state


def test_hiring_in_open_slot_increases_payroll(legacy_state: ActOneState) -> None:
    initial_teams = development_teams(legacy_state)
    initial_payroll = calculate_development_payroll(
        legacy_state.hired_development_team_grades
    )
    with pytest.raises(HTTPException, match="Development capacity reached") as error:
        change_development_team(legacy_state, "hire", "junior", None)
    assert error.value.status_code == 409
    assert legacy_state.development_team_ids is None

    legacy_state.hiring_capacity = 3
    assert development_teams(legacy_state) == initial_teams
    assert change_development_team(legacy_state, "hire", "junior", None)
    teams = development_teams(legacy_state)
    assert teams[:2] == initial_teams
    assert UUID(teams[2]["team_id"]).version == 4
    assert calculate_development_payroll(
        legacy_state.hired_development_team_grades
    ) == initial_payroll + Decimal(25)


def test_replace_and_dismiss_keep_surviving_team_ids(legacy_state: ActOneState) -> None:
    first_id, second_id = [
        UUID(team["team_id"]) for team in development_teams(legacy_state)
    ]
    assert change_development_team(legacy_state, "replace", "junior", first_id) is False
    assert legacy_state.development_team_ids is None

    with pytest.raises(HTTPException) as error:
        change_development_team(legacy_state, "replace", "middle", first_id)
    assert error.value.status_code == 409
    assert legacy_state.development_team_ids is None

    legacy_state.reputation_level = 1
    assert change_development_team(legacy_state, "replace", "middle", first_id)
    teams = development_teams(legacy_state)
    assert teams == [
        {"team_id": str(first_id), "grade": "middle"},
        {"team_id": str(second_id), "grade": "junior"},
    ]
    with pytest.raises(HTTPException, match="Development grade limit reached") as error:
        change_development_team(legacy_state, "replace", "middle", second_id)
    assert error.value.status_code == 409
    assert development_teams(legacy_state) == teams

    assert change_development_team(legacy_state, "dismiss", None, first_id)
    assert development_teams(legacy_state) == teams[1:]
    with pytest.raises(HTTPException, match="Development team not found") as error:
        change_development_team(legacy_state, "dismiss", None, first_id)
    assert error.value.status_code == 409
    assert development_teams(legacy_state) == teams[1:]


def test_legacy_ids_are_scoped_to_the_session_and_act(
    legacy_state: ActOneState,
) -> None:
    act_one = development_teams(legacy_state)
    assert UUID(act_one[0]["team_id"]).version == 5
    assert act_one[0]["team_id"] != act_one[1]["team_id"]
    assert development_teams(legacy_state) == act_one

    legacy_state.act_number = 2
    act_two = development_teams(legacy_state)
    assert act_two != act_one
    legacy_state.session_id = uuid4()
    assert development_teams(legacy_state) != act_two
