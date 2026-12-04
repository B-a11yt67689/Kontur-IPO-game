from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.act_one import apply_hiring_upgrade
from app.models import ActOneState
from app.strategy_tracks import infrastructure_required, track_snapshot, upgrade_track


def state_at(**changes) -> ActOneState:
    values = {
        "act_number": 1,
        "action_points": 110,
        "hiring_level": 0,
        "hiring_capacity": 2,
        "reputation_level": 0,
        "process_level": 0,
        "advertising_level": 0,
        "infrastructure_level": 0,
        "virality_position": 1,
        "experiments_per_development_team": 3,
    }
    return ActOneState(**(values | changes))


@pytest.mark.parametrize(
    ("level", "cost", "capacity", "moves", "bonus"),
    [
        (1, 30, 3, 0, 0),
        (2, 30, 4, 0, 0),
        (3, 40, 5, 0, 0),
        (4, 40, 5, 1, 0),
        (5, 40, 6, 1, 10),
        (6, 40, 6, 2, 10),
        (7, 40, 7, 2, 20),
        (8, 40, 7, 2, 20),
        (9, 40, 8, 2, 30),
    ],
)
def test_hiring_schedule(level, cost, capacity, moves, bonus):
    state = state_at(hiring_level=level - 1, action_points=cost)
    assert track_snapshot(state)["hiring"]["next"]["cost"] == cost
    assert apply_hiring_upgrade(state)
    assert state.hiring_capacity == capacity
    assert state.action_points == 0
    hiring = track_snapshot(state)["hiring"]
    assert (hiring["level"], hiring["move_limit"], hiring["starting_bonus"]) == (
        level,
        moves,
        bonus,
    )


def test_hiring_first_purchase_replay_insufficient_points_and_terminal():
    state = state_at(action_points=29)
    with pytest.raises(HTTPException, match="Not enough"):
        apply_hiring_upgrade(state, first_only=True)
    assert (state.hiring_level, state.action_points) == (0, 29)
    state.action_points = 60
    assert apply_hiring_upgrade(state, first_only=True)
    assert not apply_hiring_upgrade(state, first_only=True)
    assert (state.hiring_level, state.action_points) == (1, 30)
    terminal = state_at(hiring_level=9, hiring_capacity=8)
    with pytest.raises(HTTPException, match="unavailable"):
        apply_hiring_upgrade(terminal)
    assert terminal.action_points == 110


@pytest.mark.parametrize(
    ("level", "cost", "middle", "senior", "bonus"),
    [
        (1, 50, 1, 0, 0),
        (2, 50, 2, 0, 0),
        (3, 60, None, 0, 0),
        (4, 70, None, 1, 1),
        (5, 60, None, 2, 0),
        (6, 50, None, 3, 0),
        (7, 40, None, 4, 1),
        (8, 40, None, 5, 0),
        (9, 40, None, 5, 1),
    ],
)
def test_reputation_schedule(level, cost, middle, senior, bonus):
    state = state_at(reputation_level=level - 1, action_points=cost - 1)
    assert track_snapshot(state)["reputation"]["next"]["cost"] == cost
    with pytest.raises(HTTPException, match="Not enough"):
        upgrade_track(state, "reputation")
    assert (state.action_points, state.virality_position) == (cost - 1, 1)
    state.action_points += 1
    assert upgrade_track(state, "reputation")
    assert (state.action_points, state.virality_position) == (0, 1 + bonus)
    assert track_snapshot(state)["reputation"]["grade_limits"] == {
        "junior": None,
        "middle": middle,
        "senior": senior,
    }


def test_reputation_virality_caps_and_bonus_is_awarded_on_entry():
    state = state_at(reputation_level=3, virality_position=19, action_points=130)
    assert upgrade_track(state, "reputation")
    assert state.virality_position == 20
    assert upgrade_track(state, "reputation")
    assert state.virality_position == 20


@pytest.mark.parametrize(
    ("level", "cost", "junior", "advanced"),
    [
        (1, 40, 3, 4),
        (2, 40, 4, 4),
        (3, 40, 4, 5),
        (4, 50, 5, 5),
        (5, 50, 5, 6),
        (6, 50, 6, 6),
    ],
)
def test_process_schedule(level, cost, junior, advanced):
    state = state_at(process_level=level - 1, action_points=cost, hiring_level=5)
    process = track_snapshot(state)["process"]
    assert process["next"]["cost"] == cost
    if level >= 4:
        assert process["next"]["prerequisite"] == {"hiring_level": 6}
        with pytest.raises(HTTPException, match="prerequisite"):
            upgrade_track(state, "process")
        assert (state.process_level, state.action_points) == (level - 1, cost)
        state.hiring_level = 6
    assert upgrade_track(state, "process")
    assert state.action_points == 0
    assert state.experiments_per_development_team == junior
    assert track_snapshot(state)["process"]["experiment_limits"] == {
        "junior": junior,
        "middle": advanced,
        "senior": advanced,
    }


@pytest.mark.parametrize(
    ("level", "cost", "traffic"),
    [
        (1, 10, 960),
        (2, 20, 1140),
        (3, 20, 1320),
        (4, 20, 1500),
        (5, 20, 1800),
        (6, 20, 2100),
        (7, 30, 2700),
        (8, 30, 3000),
    ],
)
def test_advertising_schedule(level, cost, traffic):
    state = state_at(advertising_level=level - 1, action_points=cost)
    advertising = track_snapshot(state)["advertising"]
    assert advertising["next"]["cost"] == cost
    if level >= 7:
        assert advertising["next"]["prerequisite"] == {"marketing_grade": "senior"}
        with pytest.raises(HTTPException, match="prerequisite"):
            upgrade_track(state, "advertising")
        assert (state.advertising_level, state.action_points) == (level - 1, cost)
        state.marketing_roster = {"seo": "senior"}
    assert upgrade_track(state, "advertising")
    assert state.action_points == 0
    assert track_snapshot(state)["advertising"]["traffic_limit"] == traffic
    if level == 8:
        with pytest.raises(HTTPException, match="unavailable"):
            upgrade_track(state, "advertising")


@pytest.mark.parametrize(
    ("act_number", "costs"),
    [
        (1, (50, 50, 50)),
        (2, (50, 50, 50)),
        (3, (60, 60, 60)),
        (4, (70, 70, 70)),
        (5, (70, 80, 80)),
        (6, (100, 80, 80)),
    ],
)
def test_infrastructure_prices_and_sequential_purchases(act_number, costs):
    state = state_at(act_number=act_number, action_points=sum(costs) - 1)
    for level, cost in enumerate(costs, start=1):
        assert track_snapshot(state)["infrastructure"]["next"]["cost"] == cost
        if level == 3:
            with pytest.raises(HTTPException, match="Not enough"):
                upgrade_track(state, "infrastructure")
            assert (state.infrastructure_level, state.action_points) == (2, cost - 1)
            state.action_points += 1
        assert upgrade_track(state, "infrastructure")
        assert state.infrastructure_level == level
    assert state.action_points == 0
    assert track_snapshot(state)["infrastructure"]["next"] is None


def test_baseline_quotas_and_infrastructure_grade_requirements():
    snapshot = track_snapshot(state_at())
    assert snapshot["hiring"]["capacity"] == 2
    assert snapshot["process"]["experiment_limits"] == dict.fromkeys(
        ("junior", "middle", "senior"), 3
    )
    assert snapshot["reputation"]["grade_limits"] == {
        "junior": None,
        "middle": 0,
        "senior": 0,
    }
    assert snapshot["advertising"]["traffic_limit"] == 750
    assert {
        grade: infrastructure_required(grade)
        for grade in ("junior", "middle", "senior")
    } == {"junior": 0, "middle": 2, "senior": 3}


def test_infrastructure_unavailable_in_act_7():
    state = state_at(act_number=7)
    assert track_snapshot(state)["infrastructure"]["next"] is None
    with pytest.raises(HTTPException, match="unavailable"):
        upgrade_track(state, "infrastructure")
    assert (state.infrastructure_level, state.action_points) == (0, 110)


def test_completed_act_is_read_only():
    state = state_at(completed_at=datetime.now(UTC))
    assert all(
        not track["next"]["available"] for track in track_snapshot(state).values()
    )
    with pytest.raises(HTTPException, match="already closed"):
        upgrade_track(state, "reputation")
    assert (state.reputation_level, state.action_points) == (0, 110)
