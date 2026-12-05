"""Focused API check of paid strategy choices and closing the act."""

from contextlib import ExitStack
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import create_database_engine
from app.main import app
from app.models import GameSession
from tests.test_act_one_end_to_end import _prepare_team


def test_actual_rosters_and_ad_limit_drive_the_saved_finances(
    migrated_database, admin_headers, monkeypatch, request
):
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    roll = Mock(side_effect=[5, 10])  # Conversion card, then advertising roll 11.
    monkeypatch.setattr("app.act_one.secrets.randbelow", roll)
    with ExitStack() as resources:
        admin = resources.enter_context(TestClient(app, headers=admin_headers))
        team = _prepare_team(admin, resources, "Стратегии первого акта")

        def cleanup():
            engine = create_database_engine(migrated_database)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        delete(GameSession).where(GameSession.id == team.session_id)
                    )
            finally:
                engine.dispose()

        request.addfinalizer(cleanup)
        state_path = f"/sessions/{team.session_id}/state"
        assert admin.post(f"{team.act_path}/start").status_code == 200
        cfo = team.actors["cfo"]

        def read():
            response = cfo.get(state_path)
            assert response.status_code == 200, response.text
            return response.json()

        def send(role, action, status=200, **fields):
            response = team.actors[role].post(
                f"{team.act_path}/commands",
                json={
                    "command_id": str(uuid4()),
                    "expected_version": read()["version"],
                    "action": action,
                    **fields,
                },
            )
            assert response.status_code == status, response.text

        before = read()
        send("people", "hire_development", 409, grade="junior")
        send("people", "upgrade_hiring")
        assert read()["development_teams"] == before["development_teams"]
        send("people", "hire_development", grade="junior")
        send("cmo", "set_marketing_team", direction="seo", grade="junior")
        send("cmo", "set_marketing_team", direction="advertising", grade="junior")
        send("cmo", "confirm_marketing", 409, advertising_clients=960)
        send("cmo", "upgrade_strategy", track="advertising")
        send("cto", "upgrade_strategy", 409, track="infrastructure")
        assert read()["act"]["action_points"] == 30
        send("cmo", "confirm_marketing", advertising_clients=960)
        assert read()["act"]["action_points"] == 30
        send("cfo", "prepare_finances")
        send("cfo", "close_act")
        result = read()["result"]
        assert result["clients_at_end"] == 98
        assert Decimal(result["advertising_budget"]) == Decimal("124.80")
        assert Decimal(result["operating_costs"]) == Decimal("185")
        assert Decimal(result["balance_at_end"]) == Decimal("471.04")
        assert roll.call_count == 2
