"""Focused public API smoke test for completing a first act."""

from concurrent.futures import ThreadPoolExecutor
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


def test_first_act_result_is_saved_and_notified_to_both_players(
    migrated_database, auth_config, admin_headers, monkeypatch, request
):
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    roll = Mock(side_effect=[5, 10])  # Starting conversion card, then advertising 11.
    monkeypatch.setattr("app.act_one.secrets.randbelow", roll)

    with ExitStack() as resources:
        client = resources.enter_context(TestClient(app))
        client.headers.update(admin_headers)
        team = _prepare_team(client, resources, "Первый акт")
        other = _prepare_team(client, resources, "Соседний стол")

        def clear_demo_sessions():
            engine = create_database_engine(migrated_database)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        delete(GameSession).where(
                            GameSession.id.in_((team.session_id, other.session_id))
                        )
                    )
            finally:
                engine.dispose()

        request.addfinalizer(clear_demo_sessions)
        prefix = f"/sessions/{team.session_id}"
        state_path = f"{prefix}/state"
        commands = f"{team.act_path}/commands"
        result_path = f"{team.act_path}/result"
        people, cmo, cfo = (
            team.actors[name].headers.get("Authorization")
            for name in ("people", "cmo", "cfo")
        )
        finance_headers = {"Authorization": cfo}

        def state():
            response = client.get(state_path, headers=finance_headers)
            assert response.status_code == 200, response.text
            return response.json()

        def command(action, version, bearer, payload=None, command_id=None):
            return client.post(
                commands,
                headers={"Authorization": bearer},
                json={
                    "command_id": command_id or str(uuid4()),
                    "expected_version": version,
                    "action": action,
                    **(payload or {}),
                },
            )

        prepared = state()
        assert prepared["phase"] == "preparation" and prepared["version"] == 0
        assert prepared["role"] == "cfo" and prepared["act"] is None
        assert not prepared["available_actions"]
        assert other.actors["cfo"].get(state_path).status_code == 401
        assert client.post(f"{team.act_path}/start").status_code == 200
        assert state()["phase"] == "act_one"
        assert client.get(result_path, headers=finance_headers).status_code == 409

        def connect(bearer):
            return resources.enter_context(
                client.websocket_connect(
                    f"{prefix}/lobby/ws", headers={"Authorization": bearer}
                )
            )

        first, second = connect(people), connect(cfo)
        assert (
            first.receive_json()["status"]
            == second.receive_json()["status"]
            == "act_one"
        )
        notifications = []
        publish = app.state.lobby_hub.publish

        async def count_publish(session_id):
            notifications.append(session_id)
            await publish(session_id)

        monkeypatch.setattr(app.state.lobby_hub, "publish", count_publish)
        purchase_ids = [str(uuid4()), str(uuid4())]
        with ThreadPoolExecutor(2) as pool:
            purchases = list(
                pool.map(
                    lambda key: command("upgrade_hiring", 1, people, command_id=key),
                    purchase_ids,
                )
            )
        assert sorted(r.status_code for r in purchases) == [200, 409]
        bought = next(r for r in purchases if r.status_code == 200)
        purchase_id = bought.json()["command_id"]
        stale = next(r for r in purchases if r.status_code == 409)
        assert stale.json()["code"] == "stale_version"
        first.receive_json()
        second.receive_json()
        assert state()["act"]["action_points"] == 100
        assert state()["act"]["hiring_capacity"] == 3
        assert (
            command("upgrade_hiring", 1, people, command_id=purchase_id).json()
            == bought.json()
        )
        assert len(notifications) == 1

        marketing = command(
            "confirm_marketing", 2, cmo, {"hire_seo": True, "advertising_clients": 750}
        )
        assert marketing.status_code == 200, marketing.text
        first.receive_json()
        second.receive_json()
        confirmed = state()
        assert confirmed["marketing_decision"]["advertising_roll"] == 11
        assert confirmed["act"]["action_points"] == 40
        assert "close_act" not in confirmed["available_actions"]
        assert "prepare_finances" in confirmed["available_actions"]
        assert command("close_act", 3, people).status_code == 403
        direct = command("close_act", 3, cfo)
        assert direct.status_code == 409
        assert direct.json()["code"] == "finance_phase_required"
        assert "prepare_finances" in direct.json()["detail"]
        assert command("prepare_finances", 3, cfo).status_code == 200
        assert (
            first.receive_json()["status"]
            == second.receive_json()["status"]
            == "act_one_finance"
        )
        assert "close_act" in state()["available_actions"]
        assert command("close_act", 4, people).status_code == 403
        with ThreadPoolExecutor(2) as pool:
            closes = list(pool.map(lambda _: command("close_act", 4, cfo), range(2)))
        assert sorted(response.status_code for response in closes) == [200, 409]
        closed = next(response for response in closes if response.status_code == 200)
        stale = next(response for response in closes if response.status_code == 409)
        assert (
            stale.json()["code"] == "stale_version"
            and stale.json()["current_version"] == 5
        )
        close_id = closed.json()["command_id"]
        assert (
            first.receive_json()["status"]
            == second.receive_json()["status"]
            == "act_one_completed"
        )
        stored = state()["result"]
        assert command("close_act", 4, cfo, command_id=close_id).json() == closed.json()
        assert len(notifications) == 4
        historical = client.get(team.act_path, headers=finance_headers)
        assert historical.status_code == 200
        assert client.post(f"{team.act_path}/start").json() == historical.json()

        returned_client = TestClient(app)
        resources.callback(returned_client.close)
        result = returned_client.get(result_path, headers=finance_headers)
        assert result.status_code == 200, result.text
        data = result.json()
        assert data == stored
        assert data["clients_at_end"] == 85
        assert Decimal(data["gross_revenue"]) == Decimal("193.80")
        assert Decimal(data["balance_at_end"]) == Decimal("509.30")
        assert data["valuation"]["value_dollars"] == "1550"
        restored = returned_client.get(state_path, headers=finance_headers).json()
        assert restored["phase"] == "act_one_completed" and restored["version"] == 5
        assert restored["result"] == data
        assert other.actors["cfo"].get(result_path).status_code == 401
        assert (
            other.actors["cfo"]
            .get(f"/sessions/{other.session_id}/state")
            .json()["phase"]
            == "preparation"
        )
        assert roll.call_count == 2
