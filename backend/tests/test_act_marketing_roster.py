import pytest
from fastapi import HTTPException

from app.act_marketing_roster import change_marketing_team, marketing_roster
from app.models import ActOneState


def test_marketing_junior_purchases_are_independent_and_repeat_safe() -> None:
    state = ActOneState(
        action_points=60,
        reputation_level=0,
        infrastructure_level=0,
        advertising_level=0,
    )

    assert change_marketing_team(state, "seo", "junior")
    assert change_marketing_team(state, "advertising", "junior")
    assert not change_marketing_team(state, "advertising", "junior")
    assert state.action_points == 0
    assert marketing_roster(state) == {"seo": "junior", "advertising": "junior"}

    assert change_marketing_team(state, "seo", None)
    assert change_marketing_team(state, "advertising", None)
    assert state.marketing_roster == {}
    assert state.action_points == 0


def test_marketing_replacement_checks_infrastructure_and_grade_limit() -> None:
    state = ActOneState(
        action_points=200,
        reputation_level=1,
        infrastructure_level=1,
        advertising_level=0,
        marketing_roster={"advertising": "junior"},
    )

    with pytest.raises(HTTPException, match="infrastructure"):
        change_marketing_team(state, "advertising", "middle")
    assert state.marketing_roster == {"advertising": "junior"}
    assert state.action_points == 200

    state.infrastructure_level = 2
    assert change_marketing_team(state, "advertising", "middle")
    with pytest.raises(HTTPException, match="grade limit"):
        change_marketing_team(state, "seo", "middle")
    assert state.marketing_roster == {"advertising": "middle"}
    assert state.action_points == 120


def test_insufficient_points_preserve_the_current_marketing_team() -> None:
    state = ActOneState(
        action_points=89,
        reputation_level=1,
        infrastructure_level=0,
        advertising_level=0,
        marketing_roster={"seo": "junior"},
    )

    with pytest.raises(HTTPException, match="action points"):
        change_marketing_team(state, "seo", "middle")
    assert state.marketing_roster == {"seo": "junior"}
    assert state.action_points == 89


@pytest.mark.parametrize("replacement", [None, "junior"])
def test_high_advertising_level_preserves_last_senior(
    replacement: str | None,
) -> None:
    state = ActOneState(
        action_points=100,
        reputation_level=4,
        infrastructure_level=3,
        advertising_level=7,
        marketing_roster={"seo": "senior", "advertising": "junior"},
    )

    with pytest.raises(HTTPException, match="Senior"):
        change_marketing_team(state, "seo", replacement)
    assert state.marketing_roster == {"seo": "senior", "advertising": "junior"}
    assert state.action_points == 100


def test_legacy_confirmation_exposes_frozen_junior_roster() -> None:
    state = ActOneState(
        marketing_decision={"hire_seo": True, "advertising_clients": 500}
    )
    assert marketing_roster(state) == {"seo": "junior", "advertising": "junior"}
    assert state.marketing_roster is None
    with pytest.raises(HTTPException, match="confirmed"):
        change_marketing_team(state, "seo", None)
