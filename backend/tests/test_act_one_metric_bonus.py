"""Starting metric bonus command on a real PostgreSQL database."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.models import ActOneState, GameSession
from tests.test_act_one_hiring import hiring_path
from tests.test_act_one_snapshot import snapshot_path
from tests.test_act_one_start import client as client
from tests.test_act_one_start import engine as engine
from tests.test_act_one_start import prepared_team as prepared_team
from tests.test_act_one_start import start_path, stored_state
from tests.test_captain import create_session, join_session, wait_for_blocked_request
from tests.test_roles import participant_headers


def bonus_path(session_id):
    return f"/sessions/{session_id}/acts/1/starting-bonus/metric/apply"


def start_with_roll(client, monkeypatch, session_id, roll):
    monkeypatch.setattr("app.act_one.secrets.randbelow", lambda _: roll - 1)
    response = client.post(start_path(session_id))
    assert response.status_code == 200
    return response.json()


def update_state(engine, session_id, **fields):
    with engine.begin() as connection:
        connection.execute(
            ActOneState.__table__.update()
            .where(ActOneState.session_id == UUID(session_id))
            .values(**fields)
        )


@pytest.mark.parametrize(
    "roll, code, last_value",
    [
        (2, "virality", "0.49"),
        (3, "retention", "0.77"),
        (4, "orders_per_client", "2.35"),
        (5, "average_price", "2.85"),
        (6, "payment_conversion", "0.155"),
    ],
)
def test_advances_only_saved_metric_and_retry_reads_current_state(
    client, engine, prepared_team, monkeypatch, roll, code, last_value
):
    session_id, members = prepared_team
    started = start_with_roll(client, monkeypatch, session_id, roll)
    field = f"{code}_position"
    update_state(engine, session_id, **{field: 19})
    before = stored_state(engine, session_id)
    headers = participant_headers(members[0])
    response = client.post(bonus_path(session_id), headers=headers)
    assert response.status_code == 200
    expected = {
        **started,
        "metrics": {**started["metrics"], code: {"position": 20, "value": last_value}},
        "starting_bonus": {**started["starting_bonus"], "available": False},
    }
    assert response.json() == expected
    assert dict(stored_state(engine, session_id)) == {
        **before,
        "version": before["version"] + 1,
        field: 20,
        "starting_bonus_available": False,
    }
    purchased = client.post(
        hiring_path(session_id), headers=participant_headers(members[2])
    )
    assert purchased.status_code == 200
    with TestClient(app) as reconnected:
        retry = reconnected.post(bonus_path(session_id), headers=headers, json={})
        retry_null = reconnected.post(
            bonus_path(session_id),
            headers={**headers, "Content-Type": "application/json"},
            content="null",
        )
        read = reconnected.get(snapshot_path(session_id), headers=headers)
    assert retry.status_code == retry_null.status_code == read.status_code == 200
    assert retry.json() == retry_null.json() == read.json() == purchased.json()
    assert retry.json()["metrics"] == expected["metrics"]
    assert stored_state(engine, session_id)["version"] == before["version"] + 2


@pytest.mark.parametrize("roll", [1, 7, 8, 9, 10])
def test_other_bonus_types_retain_their_own_availability(
    client, engine, prepared_team, monkeypatch, roll
):
    session_id, members = prepared_team
    start_with_roll(client, monkeypatch, session_id, roll)
    before = stored_state(engine, session_id)
    response = client.post(
        bonus_path(session_id), headers=participant_headers(members[0])
    )
    assert response.status_code == 409
    assert stored_state(engine, session_id) == before


def test_full_track_keeps_right_available(client, engine, prepared_team, monkeypatch):
    session_id, members = prepared_team
    start_with_roll(client, monkeypatch, session_id, 4)
    update_state(engine, session_id, orders_per_client_position=20)
    before = stored_state(engine, session_id)
    assert before["starting_bonus_available"]
    response = client.post(
        bonus_path(session_id), headers=participant_headers(members[0])
    )
    assert response.status_code == 409
    assert stored_state(engine, session_id) == before


def test_session_membership_and_captainship_precede_phase_and_card_checks(
    client, engine, prepared_team, monkeypatch
):
    session_id, members = prepared_team
    captain = join_session(client, session_id, "Капитан без игровой роли")
    assert (
        client.put(
            f"/sessions/{session_id}/preparation/captain",
            json={"participant_id": captain["id"]},
        ).status_code
        == 200
    )
    other = create_session(client)
    outsider = join_session(client, other, "Другая команда")
    path = bonus_path(session_id)
    with TestClient(app) as anonymous:
        denied = [
            anonymous.post(path),
            anonymous.post(path, headers={"Authorization": "Bearer invalid"}),
            client.post(path),
            anonymous.post(path, headers=participant_headers(outsider)),
            anonymous.post(bonus_path(uuid4()), headers=participant_headers(captain)),
        ]
    for response in denied:
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
    for member in members:
        assert client.post(path, headers=participant_headers(member)).status_code == 403
    headers = participant_headers(captain)
    assert client.post(path, headers=headers).status_code == 409
    start_with_roll(client, monkeypatch, session_id, 2)
    before = stored_state(engine, session_id)
    assert client.post(path, headers=participant_headers(members[0])).status_code == 403
    assert stored_state(engine, session_id) == before
    assert client.post(path, headers=headers).status_code == 200


@pytest.mark.parametrize("field", ["metric", "position", "roll"])
def test_rejects_client_selected_bonus_parameters(field):
    with TestClient(app) as client:
        response = client.post(
            bonus_path(uuid4()),
            headers={"Authorization": "Bearer test"},
            json={field: 3},
        )
    assert response.status_code == 422


@pytest.mark.parametrize("status", ["finished", "missing_state"])
def test_requires_active_act_and_saved_state(
    client, engine, prepared_team, monkeypatch, status
):
    session_id, members = prepared_team
    start_with_roll(client, monkeypatch, session_id, 2)
    with engine.begin() as connection:
        if status == "missing_state":
            connection.execute(
                ActOneState.__table__.delete().where(
                    ActOneState.session_id == UUID(session_id)
                )
            )
        else:
            connection.execute(
                GameSession.__table__.update()
                .where(GameSession.id == UUID(session_id))
                .values(status=status)
            )
    before = stored_state(engine, session_id)
    response = client.post(
        bonus_path(session_id), headers=participant_headers(members[0])
    )
    assert response.status_code == 409
    assert stored_state(engine, session_id) == before


def test_concurrent_applications_wait_then_advance_once(
    client, engine, prepared_team, monkeypatch
):
    session_id, members = prepared_team
    start_with_roll(client, monkeypatch, session_id, 3)
    headers = participant_headers(members[0])
    with ThreadPoolExecutor(max_workers=2) as executor:
        with engine.begin() as connection:
            connection.execute(
                text("SELECT id FROM game_sessions WHERE id = :id FOR UPDATE"),
                {"id": session_id},
            )
            blocker = connection.scalar(text("SELECT pg_backend_pid()"))
            first = executor.submit(
                client.post, bonus_path(session_id), headers=headers
            )
            first_pid = wait_for_blocked_request(connection, blocker)
            second = executor.submit(
                client.post, bonus_path(session_id), headers=headers
            )
            wait_for_blocked_request(connection, first_pid)
        responses = [future.result(timeout=5) for future in (first, second)]
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert responses[0].json()["metrics"]["retention"] == {
        "position": 2,
        "value": "0.33",
    }
    saved = stored_state(engine, session_id)
    assert saved["retention_position"] == 2
    assert not saved["starting_bonus_available"]
