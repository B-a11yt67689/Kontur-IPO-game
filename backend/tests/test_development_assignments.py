from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.development_assignments import (
    assign_development,
    check_development_replacement,
    check_infrastructure_upgrade,
    detach_development_team,
    infrastructure_assignment_cost,
)
from app.development_roster import development_teams
from app.development_work import read_work
from app.models import ActOneState


@pytest.fixture
def state() -> ActOneState:
    return ActOneState(
        session_id=uuid4(),
        act_number=1,
        action_points=200,
        infrastructure_level=1,
        hiring_level=4,
        hired_development_team_grades=["junior", "middle", "senior"],
    )


def _team_ids(state: ActOneState) -> list[UUID]:
    return [UUID(team["team_id"]) for team in development_teams(state)]


def test_one_assignment_per_team_and_one_team_per_metric(state: ActOneState) -> None:
    junior, middle, _ = _team_ids(state)
    with pytest.raises(HTTPException, match="Development team not found"):
        assign_development(state, uuid4(), "virality")
    with pytest.raises(HTTPException, match="Unknown development target"):
        assign_development(state, junior, "unknown")
    assert state.development_work is None

    assert assign_development(state, junior, "virality")
    assert not assign_development(state, junior, "virality")
    with pytest.raises(HTTPException, match="Metric already has a team") as error:
        assign_development(state, middle, "virality")
    assert error.value.status_code == 409
    assert assign_development(state, junior, "retention")
    assert assign_development(state, middle, "virality")
    assert read_work(state)["assignments"] == {
        str(junior): "retention",
        str(middle): "virality",
    }


def test_move_limit_counts_distinct_teams_and_survives_detours(
    state: ActOneState,
) -> None:
    junior, middle, _ = _team_ids(state)
    assert assign_development(state, junior, "virality")
    assert assign_development(state, middle, "retention")
    assert assign_development(state, junior, None)
    assert assign_development(state, junior, "average_price")
    assert assign_development(state, junior, "orders_per_client")
    assert assign_development(state, middle, "infrastructure")
    before = read_work(state)
    with pytest.raises(HTTPException, match="Metric move limit reached"):
        assign_development(state, middle, "virality")
    assert read_work(state) == before
    assert before["moved_teams"] == [str(junior)]
    assert before["last_metrics"][str(middle)] == "retention"
    assert assign_development(state, middle, "retention")


def test_repeated_infrastructure_assignment_charges_each_entry(
    state: ActOneState,
) -> None:
    state.act_number = 6
    junior, middle, _ = _team_ids(state)
    assert infrastructure_assignment_cost(state, "junior") == 100
    assert assign_development(state, junior, "infrastructure")
    assert not assign_development(state, junior, "infrastructure")
    assert state.action_points == 100
    assert assign_development(state, junior, None)
    assert state.action_points == 100
    assert assign_development(state, junior, "infrastructure")
    assert state.action_points == 0
    before = read_work(state)
    with pytest.raises(HTTPException, match="Not enough action points"):
        assign_development(state, middle, "infrastructure")
    assert state.action_points == 0
    assert read_work(state) == before


@pytest.mark.parametrize(
    ("level", "act_number", "expected_prices"),
    [
        (0, 1, (None, None, None)),
        (1, 1, (50, 50, 50)),
        (2, 5, (None, 80, 80)),
        (3, 6, (None, None, 80)),
        (3, 7, (None, None, None)),
    ],
)
def test_infrastructure_tariff_by_level_act_and_grade(
    state: ActOneState,
    level: int,
    act_number: int,
    expected_prices: tuple[int | None, ...],
) -> None:
    state.infrastructure_level = level
    state.act_number = act_number
    for team, cost in zip(development_teams(state), expected_prices, strict=True):
        state.action_points = 100
        team_id = UUID(team["team_id"])
        assert infrastructure_assignment_cost(state, team["grade"]) == cost
        if cost is None:
            before = read_work(state)
            detail = (
                "unavailable" if level == 0 or act_number == 7 else "grade is too low"
            )
            with pytest.raises(HTTPException, match=detail) as error:
                assign_development(state, team_id, "infrastructure")
            assert error.value.status_code == 409
            assert read_work(state) == before
            assert state.action_points == 100
        else:
            assert assign_development(state, team_id, "infrastructure")
            assert state.action_points == 100 - cost


def test_experiment_prevents_team_from_evading_assignment_lock(
    state: ActOneState,
) -> None:
    junior, _, _ = _team_ids(state)
    assert assign_development(state, junior, "retention")
    work = read_work(state)
    work["experiments"] = [{"team_id": str(junior)}]
    state.development_work = work
    assert not assign_development(state, junior, "retention")

    for target in (None, "virality", "infrastructure"):
        with pytest.raises(HTTPException, match="already ran an experiment"):
            assign_development(state, junior, target)
    with pytest.raises(HTTPException, match="already ran an experiment"):
        detach_development_team(state, junior)
    with pytest.raises(HTTPException, match="already ran an experiment"):
        check_development_replacement(state, junior, "middle")
    check_development_replacement(state, junior, "junior")
    assert state.action_points == 200
    assert read_work(state) == work


def test_roster_and_upgrade_guards_preserve_infrastructure_grade(
    state: ActOneState,
) -> None:
    junior, middle, _ = _team_ids(state)
    assert assign_development(state, junior, "infrastructure")
    with pytest.raises(HTTPException, match="grade is too low"):
        check_infrastructure_upgrade(state, 2)
    detach_development_team(state, junior)
    assert read_work(state)["assignments"] == {}
    assert state.action_points == 150
    check_infrastructure_upgrade(state, 2)

    state.infrastructure_level = 2
    assert assign_development(state, middle, "infrastructure")
    with pytest.raises(HTTPException, match="grade is too low"):
        check_development_replacement(state, middle, "junior")
    check_development_replacement(state, middle, "senior")
    with pytest.raises(HTTPException, match="grade is too low"):
        check_infrastructure_upgrade(state, 3)


def test_dismissal_keeps_used_move_quota(state: ActOneState) -> None:
    junior, middle, _ = _team_ids(state)
    assert assign_development(state, junior, "virality")
    assert assign_development(state, junior, "retention")
    detach_development_team(state, junior)
    work = read_work(state)
    assert work["assignments"] == {}
    assert work["last_metrics"] == {}
    assert work["moved_teams"] == [str(junior)]
    assert assign_development(state, middle, "virality")
    with pytest.raises(HTTPException, match="Metric move limit reached"):
        assign_development(state, middle, "retention")
