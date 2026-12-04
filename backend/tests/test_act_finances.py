"""First-act operating P&L, phase recovery and competing decisions over HTTP."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import create_database_engine
from app.main import app
from app.models import GameSession
from tests.test_act_one_end_to_end import _prepare_team


@pytest.fixture
def finance_table(migrated_database, admin_headers, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    roll = Mock(side_effect=[5, 10])
    monkeypatch.setattr("app.act_one.secrets.randbelow", roll)
    with ExitStack() as resources:
        admin = resources.enter_context(TestClient(app, headers=admin_headers))
        team = _prepare_team(admin, resources, "Финансы")
        other = _prepare_team(admin, resources, "Другой стол")
        try:
            assert admin.post(f"{team.act_path}/start").status_code == 200
            yield admin, team, other, roll
        finally:
            engine = create_database_engine(migrated_database)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        delete(GameSession).where(
                            GameSession.id.in_([team.session_id, other.session_id])
                        )
                    )
            finally:
                engine.dispose()


def command(team, role, action, version, *, command_id=None, **data):
    return team.actors[role].post(
        f"{team.act_path}/commands",
        json={
            "command_id": str(command_id or uuid4()),
            "expected_version": version,
            "action": action,
            **data,
        },
    )


def state(team):
    response = team.actors["cfo"].get(f"/sessions/{team.session_id}/state")
    assert response.status_code == 200, response.text
    return response.json()


def test_prepare_freezes_confirmed_financials_and_replays(finance_table):
    admin, team, other, roll = finance_table
    cfo = team.actors["cfo"]
    before = state(team)
    assert before["finance"] is None
    assert "prepare_finances" not in before["available_actions"]
    assert command(team, "people", "prepare_finances", 1).status_code == 403
    foreign = other.actors["cfo"].post(
        f"{team.act_path}/commands",
        json={
            "action": "prepare_finances",
            "command_id": str(uuid4()),
            "expected_version": 1,
        },
    )
    assert foreign.status_code == 401
    early = command(team, "cfo", "prepare_finances", 1)
    assert early.status_code == 409 and early.json()["code"] == "marketing_pending"
    for field in ("balance", "revenue", "roll"):
        assert (
            command(team, "cfo", "prepare_finances", 1, **{field: 5}).status_code == 422
        )
    assert state(team) == before
    assert (
        command(
            team, "cmo", "confirm_marketing", 1, hire_seo=True, advertising_clients=750
        ).status_code
        == 200
    )
    confirmed = state(team)
    assert "prepare_finances" in confirmed["available_actions"]
    preview = cfo.post(
        f"{team.act_path}/marketing/preview",
        json={
            "seo_team_grades": ["junior"],
            "advertising": {"grade": "junior", "roll": 11, "advertising_clients": 750},
        },
    )
    assert preview.status_code == 200 and state(team) == confirmed
    identifier = uuid4()
    prepared = command(team, "cfo", "prepare_finances", 2, command_id=identifier)
    assert prepared.status_code == 200, prepared.text
    assert prepared.json()["phase"] == "act_one_finance"
    assert prepared.json()["version"] == 3
    with TestClient(app, headers=cfo.headers) as reader:
        saved = reader.get(f"/sessions/{team.session_id}/state").json()
    assert saved["phase"] == "act_one_finance" and saved["version"] == 3
    finance = saved["finance"]
    assert (
        finance["prepared_version"] == saved["version"] and finance["act_number"] == 1
    )
    assert finance["inputs"] == {
        "balance_at_start": "675.00",
        "clients_at_start": 60,
        "development_team_grades": ["junior", "junior"],
        "seo_team_grades": ["junior"],
        "advertising_grade": "junior",
        "advertising_roll": 11,
        "advertising_clients": 750,
        "metrics": saved["act"]["metrics"],
    }
    pnl = finance["pnl"]
    groups = {"retained": 18, "viral": 4, "new_paying": 63, "clients_at_end": 85}
    assert preview.json()["paying_clients"] == groups
    for field, value in {
        **groups,
        "clients_at_start": 60,
        "seo_clients": 300,
        "advertising_clients": 750,
    }.items():
        assert pnl[field] == value
    for field, value in {
        "arpc": "2.28",
        "unit_cogs": "1",
        "gross_revenue": "193.80",
        "total_cogs": "102.00",
        "advertising_budget": "97.50",
        "development_payroll": "50",
        "marketing_payroll": "20",
        "support_payroll": "60",
        "business_costs": "30",
        "operating_costs": "160",
        "operating_result": "-165.70",
        "balance_at_start": "675.00",
        "balance_after_operations": "509.30",
    }.items():
        assert isinstance(pnl[field], str) and Decimal(pnl[field]) == Decimal(value)
    assert finance["balance_after_operations"] == pnl["balance_after_operations"]
    to_actual = {
        "result": "operating_result",
        "balance_after_result": "balance_after_operations",
    }
    for field, value in preview.json()["pnl"].items():
        assert value == pnl[to_actual.get(field, field)]
    assert (
        command(team, "cfo", "prepare_finances", 2, command_id=identifier).json()
        == prepared.json()
    )
    assert (
        command(team, "cfo", "prepare_finances", 3, command_id=identifier).json()[
            "code"
        ]
        == "command_id_reused"
    )
    assert command(team, "people", "upgrade_hiring", 3).status_code == 409
    assert (
        team.actors["people"].post(f"{team.act_path}/hiring/upgrade").status_code == 409
    )
    assert (
        team.actors["cto"]
        .post(f"{team.act_path}/starting-bonus/metric/apply")
        .status_code
        == 409
    )
    assert cfo.get(f"{team.act_path}/result").json()["code"] == "act_result_pending"
    assert (
        cfo.get(team.act_path).json()
        == admin.post(f"{team.act_path}/start").json()
        == saved["act"]
    )
    assert state(team) == saved and roll.call_count == 2
    closed = command(team, "cfo", "close_act", 3)
    assert closed.status_code == 200 and closed.json()["phase"] == "act_one_completed"
    result = cfo.get(f"{team.act_path}/result").json()
    assert Decimal(result["balance_at_end"]) == Decimal("509.30")
    assert result["operating_result"] == pnl["operating_result"]
    assert (
        command(team, "cfo", "prepare_finances", 2, command_id=identifier).json()
        == prepared.json()
    )


def test_preparation_and_team_purchase_use_one_version(finance_table):
    _, team, _, _ = finance_table
    team_id = state(team)["development_teams"][0]["team_id"]
    assert (
        command(
            team,
            "cto",
            "assign_development",
            1,
            team_id=team_id,
            target="average_price",
        ).status_code
        == 200
    )
    assert command(team, "cto", "run_experiment", 2, team_id=team_id).status_code == 200
    assert command(team, "people", "upgrade_hiring", 3).status_code == 200
    assert (
        command(team, "cmo", "confirm_marketing", 4, hire_seo=False).status_code == 200
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        prepare = pool.submit(command, team, "cfo", "prepare_finances", 5)
        hire = pool.submit(
            command, team, "people", "hire_development", 5, grade="junior"
        )
        prepared, hired = prepare.result(), hire.result()
    assert sorted([prepared.status_code, hired.status_code]) == [200, 409]
    loser = hired if prepared.status_code == 200 else prepared
    assert (
        loser.json()["code"] == "stale_version" and loser.json()["current_version"] == 6
    )
    latest = state(team)
    if hired.status_code == 200:
        assert latest["finance"] is None and latest["phase"] == "act_one"
        assert command(team, "cfo", "prepare_finances", 6).status_code == 200
        latest = state(team)
    finance = latest["finance"]
    assert finance["prepared_version"] == latest["version"]
    assert finance["inputs"]["metrics"] == latest["act"]["metrics"]
    assert finance["inputs"]["metrics"]["average_price"]["position"] == 2
    expected_teams = 3 if hired.status_code == 200 else 2
    assert finance["inputs"]["development_team_grades"] == ["junior"] * expected_teams
    assert Decimal(finance["pnl"]["development_payroll"]) == 25 * expected_teams
