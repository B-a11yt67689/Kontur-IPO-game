"""Public API smoke for assignments, rolls, infrastructure and closing the act."""

from contextlib import ExitStack
from decimal import Decimal
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.main import app
from app.models import ActOneState, GameSession
from app.technical_debt import read_debt_assessment
from tests.test_act_one_end_to_end import _prepare_team


def test_development_and_advertising_decisions_survive_first_act_close(
    migrated_database, admin_headers, monkeypatch, request
):
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    # d10: 7 and 8; d12: 10 then 9; d20: 11.
    dice = Mock(side_effect=[6, 7, 9, 8, 10])
    monkeypatch.setattr("app.act_one.secrets.randbelow", dice)
    with ExitStack() as resources:
        admin = resources.enter_context(TestClient(app, headers=admin_headers))
        product = _prepare_team(admin, resources, "Эксперименты")
        platform = _prepare_team(admin, resources, "Инфраструктура")

        def cleanup():
            engine = create_database_engine(migrated_database)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        delete(GameSession).where(
                            GameSession.id.in_(
                                (product.session_id, platform.session_id)
                            )
                        )
                    )
            finally:
                engine.dispose()

        request.addfinalizer(cleanup)
        assigned_captain = admin.put(
            f"/sessions/{platform.session_id}/preparation/captain",
            json={"participant_id": platform.members["cfo"]["id"]},
        )
        assert assigned_captain.status_code == 200
        for team in (product, platform):
            assert admin.post(f"{team.act_path}/start").status_code == 200

        def snapshot(team):
            response = team.actors["cfo"].get(f"/sessions/{team.session_id}/state")
            assert response.status_code == 200, response.text
            return response.json()

        def send(team, role, action, status=200, retry=False, **fields):
            path = f"{team.act_path}/commands"
            data = {
                "command_id": str(uuid4()),
                "expected_version": snapshot(team)["version"],
                "action": action,
                **fields,
            }
            client = team.actors[role]
            response = client.post(path, json=data)
            assert response.status_code == status, response.text
            if retry:
                assert client.post(path, json=data).json() == response.json()

        team_id, idle_id = (
            row["team_id"] for row in snapshot(product)["development_teams"]
        )
        send(product, "cto", "use_experiment_bonus", 409, team_id=team_id)
        send(
            product,
            "cto",
            "assign_development",
            team_id=team_id,
            target="average_price",
        )
        send(
            product,
            "cto",
            "assign_development",
            409,
            team_id=idle_id,
            target="average_price",
        )
        send(product, "cto", "run_experiment", retry=True, team_id=team_id)
        send(product, "cto", "use_experiment_bonus", retry=True, team_id=team_id)
        work = snapshot(product)["development_work"]
        assert [entry["roll"] for entry in work["experiments"]] == [10, 9]
        assert snapshot(product)["act"]["metrics"]["average_price"]["position"] == 2

        assert snapshot(platform)["technical_debt"]["risk_level"] == 1
        send(platform, "cto", "use_infrastructure_bonus", 403)
        send(platform, "cfo", "use_infrastructure_bonus", retry=True)
        assert snapshot(platform)["technical_debt"]["risk_level"] == 0
        assert snapshot(product)["technical_debt"]["risk_level"] == 1

        send(product, "cmo", "set_marketing_team", direction="seo", grade="junior")
        send(
            product,
            "cmo",
            "set_marketing_team",
            direction="advertising",
            grade="junior",
        )
        send(product, "cmo", "confirm_marketing", retry=True, advertising_clients=750)
        assert Decimal(
            snapshot(product)["marketing_actual"]["advertising_budget"]
        ) == Decimal("97.50")
        send(product, "cfo", "prepare_finances")
        send(product, "cfo", "close_act", retry=True)
        completed = snapshot(product)
        assert completed["phase"] == "act_one_completed"
        assert completed["result"]["clients_at_end"] == 85
        assert Decimal(completed["result"]["balance_at_end"]) == Decimal("514.40")
        assert (
            completed["development_work"]["assessment"] == completed["technical_debt"]
        )
        assert dice.call_count == 5

        next_act = ActOneState(
            session_id=UUID(product.session_id),
            act_number=2,
            infrastructure_level=0,
            hired_development_team_grades=["junior", "junior"],
        )
        engine = create_database_engine(migrated_database)
        try:
            with Session(engine) as session:
                next_debt = read_debt_assessment(session, next_act)
        finally:
            engine.dispose()
        assert next_debt["carried_debt"] == completed["technical_debt"]["total_debt"]
        assert next_debt["total_debt"] == 8
