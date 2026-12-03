"""CFO marketing forecasts, safe validation and persisted-state isolation."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from app.act_one_schemas import ActOneSnapshot, MarketingPreviewInputs
from app.main import app
from app.metric_tracks import get_metric_value
from app.models import ActOneState, GameSession
from tests.test_act_one_snapshot import snapshot_path
from tests.test_act_one_start import client as client
from tests.test_act_one_start import engine as engine
from tests.test_act_one_start import prepared_team as prepared_team
from tests.test_act_one_start import start_path, stored_state
from tests.test_captain import create_session, join_session
from tests.test_roles import participant_headers

EXPECTED = {
    "marketing": {
        "seo_clients": 300,
        "advertising_clients": 750,
        "advertising_budget": "97.50",
        "marketing_payroll": "20",
    },
    "paying_clients": {
        "retained": 18,
        "viral": 4,
        "new_paying": 63,
        "clients_at_end": 85,
    },
    "pnl": {
        "arpc": "2.28",
        "gross_revenue": "193.80",
        "unit_cogs": "1",
        "total_cogs": "102.0",
        "business_costs": "30",
        "operating_costs": "160",
        "result": "-165.70",
        "balance_after_result": "509.30",
    },
}


def preview_path(session_id):
    return f"/sessions/{session_id}/acts/1/marketing/preview"


@pytest.fixture
def payload():
    return {
        "seo_team_grades": ["junior"],
        "advertising": {"grade": "junior", "roll": 11, "advertising_clients": 750},
    }


@pytest.fixture
def validation_client(monkeypatch):
    database = Mock(side_effect=AssertionError("Invalid preview accessed DB"))
    monkeypatch.setattr("app.act_one.create_database_engine", database)
    with TestClient(app, headers={"Authorization": "Bearer validation-only"}) as http:
        yield http
    database.assert_not_called()


@pytest.fixture
def service_snapshot(monkeypatch):
    snapshot = ActOneSnapshot(
        session_id=uuid4(),
        started_at=datetime(2026, 12, 3, tzinfo=UTC),
        balance=Decimal("675.00"),
        clients=60,
        action_points=130,
        hiring_level=0,
        hiring_capacity=2,
        hired_development_team_grades=["junior", "junior"],
        experiments_per_development_team=3,
        starting_bonus={
            "roll": 6,
            "code": "payment_conversion",
            "description": "+1 шаг конверсии в оплату",
            "available": True,
        },
        metrics={
            code: {"position": 1, "value": get_metric_value(code, 1)}
            for code in (
                "orders_per_client",
                "average_price",
                "payment_conversion",
                "retention",
                "virality",
            )
        },
    )
    read = Mock(return_value=snapshot)
    monkeypatch.setattr("app.act_one.read_act_one", read)
    return snapshot, read


def test_service_forecast_serializes_nested_results_and_authorizes_cfo(
    validation_client, service_snapshot, payload
):
    snapshot, read = service_snapshot
    original = snapshot.model_copy(deep=True)
    response = validation_client.post(preview_path(snapshot.session_id), json=payload)
    assert response.status_code == 200
    assert response.json() == EXPECTED
    read.assert_called_once_with(
        snapshot.session_id, "validation-only", required_role="cfo"
    )
    assert snapshot == original


@pytest.mark.parametrize(
    "overrides,clients,payroll,budget,revenue,result,balance",
    [
        ({}, 40, "10", "0", "91.20", "-106.80", "568.20"),
        ({"advertising": None}, 40, "10", "0", "91.20", "-106.80", "568.20"),
        (
            {"seo_team_grades": []},
            22,
            "0",
            "0",
            "50.16",
            "-116.24",
            "558.76",
        ),
        (
            {"advertising": {"grade": "junior", "roll": 11, "advertising_clients": 0}},
            40,
            "20",
            "0.00",
            "91.20",
            "-116.80",
            "558.20",
        ),
    ],
)
def test_service_no_ads_empty_roster_and_zero_traffic_salary(
    validation_client,
    service_snapshot,
    overrides,
    clients,
    payroll,
    budget,
    revenue,
    result,
    balance,
):
    snapshot, _ = service_snapshot
    response = validation_client.post(
        preview_path(snapshot.session_id),
        json={"seo_team_grades": ["junior"], **overrides},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["paying_clients"]["clients_at_end"] == clients
    assert data["marketing"]["marketing_payroll"] == payroll
    assert data["marketing"]["advertising_budget"] == budget
    assert data["marketing"]["advertising_clients"] == 0
    assert data["pnl"]["gross_revenue"] == revenue
    assert data["pnl"]["result"] == result
    assert data["pnl"]["balance_after_result"] == balance


def test_service_decimal_overflow_is_safe_422(
    validation_client, service_snapshot, payload
):
    snapshot, _ = service_snapshot
    snapshot.metrics.average_price.value = Decimal("1e999999")
    snapshot.metrics.orders_per_client.value = Decimal("1e999999")
    response = validation_client.post(preview_path(snapshot.session_id), json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Marketing inputs cannot be represented"}


@pytest.mark.parametrize("failure", ["configuration", "connection"])
def test_service_database_connection_errors_are_sanitized(
    monkeypatch, payload, failure
):
    error = (
        ValueError("private DSN sentinel")
        if failure == "configuration"
        else OperationalError("private SQL sentinel", {}, Exception("private DSN"))
    )
    monkeypatch.setattr("app.act_one.create_database_engine", Mock(side_effect=error))
    with TestClient(app, headers={"Authorization": "Bearer participant"}) as http:
        response = http.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 503
    assert response.json() == {"detail": "Act one unavailable"}
    assert "sentinel" not in response.text


def test_missing_bearer_is_rejected_without_database(monkeypatch, payload):
    database = Mock(side_effect=AssertionError("Missing Bearer accessed DB"))
    monkeypatch.setattr("app.act_one.create_database_engine", database)
    with TestClient(app) as http:
        response = http.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    database.assert_not_called()


@pytest.mark.parametrize(
    "roster", [None, "junior", {}, True, 1, ["intern"], ["Junior"], [True], [None]]
)
def test_validation_requires_array_of_known_grades(validation_client, payload, roster):
    response = validation_client.post(
        preview_path(uuid4()), json={**payload, "seo_team_grades": roster}
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid act one request"}


@pytest.mark.parametrize("field", ["roll", "advertising_clients"])
@pytest.mark.parametrize("value", [True, False, 1.0, "1", None, -1, "NaN", [], {}])
def test_validation_requires_strict_campaign_counts(
    validation_client, payload, field, value
):
    payload["advertising"][field] = value
    response = validation_client.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid act one request"}


@pytest.mark.parametrize("roll", [0, 21])
def test_validation_rejects_out_of_range_roll(validation_client, payload, roll):
    payload["advertising"]["roll"] = roll
    response = validation_client.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize("field", ["grade", "roll", "advertising_clients"])
def test_validation_rejects_partial_campaign(validation_client, payload, field):
    del payload["advertising"][field]
    response = validation_client.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize("campaign", [{}, [], "junior", True, 1])
def test_validation_rejects_invalid_campaign_shape(
    validation_client, payload, campaign
):
    response = validation_client.post(
        preview_path(uuid4()), json={**payload, "advertising": campaign}
    )
    assert response.status_code == 422


@pytest.mark.parametrize("grade", [None, True, 1, "intern", "Junior", " senior"])
def test_validation_rejects_unknown_campaign_grade(validation_client, payload, grade):
    payload["advertising"]["grade"] = grade
    response = validation_client.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 422


def test_validation_requires_seo_roster_even_when_empty(validation_client, payload):
    del payload["seo_team_grades"]
    assert (
        validation_client.post(preview_path(uuid4()), json=payload).status_code == 422
    )


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    "field", ["balance", "payment_conversion", "act_number", "advertising_budget"]
)
def test_validation_forbids_extra_fields(validation_client, payload, nested, field):
    target = payload["advertising"] if nested else payload
    target[field] = "private sentinel"
    response = validation_client.post(preview_path(uuid4()), json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid act one request"}
    assert "sentinel" not in response.text


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e10000"])
@pytest.mark.parametrize("field", ["roll", "advertising_clients", "private_extra"])
def test_validation_handles_raw_nonfinite_json(
    validation_client, payload, number, field
):
    payload["advertising"][field] = "RAW_NUMBER"
    raw = json.dumps(payload).replace('"RAW_NUMBER"', number)
    response = validation_client.post(
        preview_path(uuid4()), content=raw, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid act one request"}


@pytest.mark.parametrize("body", ["{", "private malformed sentinel", "null", "[]", "1"])
def test_validation_handles_malformed_and_nonobject_json(validation_client, body):
    response = validation_client.post(
        preview_path(uuid4()),
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid act one request"}
    assert "sentinel" not in response.text


def test_schema_requires_roster_and_all_campaign_fields():
    schema = app.openapi()["components"]["schemas"]
    assert schema["MarketingPreviewInputs"]["required"] == ["seo_team_grades"]
    assert schema["MarketingPreviewInputs"]["additionalProperties"] is False
    assert set(schema["AdvertisingCampaignInputs"]["required"]) == {
        "grade",
        "roll",
        "advertising_clients",
    }
    assert schema["AdvertisingCampaignInputs"]["additionalProperties"] is False
    assert MarketingPreviewInputs(seo_team_grades=[]).advertising is None


def test_preview_matches_example_and_repeats_with_one_select_and_no_writes(
    client, engine, prepared_team, payload, monkeypatch
):
    session_id, members = prepared_team
    monkeypatch.setattr("app.act_one.secrets.randbelow", Mock(return_value=5))
    started = client.post(start_path(session_id))
    assert started.status_code == 200
    before = stored_state(engine, session_id)
    random = Mock(side_effect=AssertionError("Preview rolled RNG"))
    monkeypatch.setattr("app.act_one.secrets.randbelow", random)
    statements = []
    event.listen(
        engine,
        "before_cursor_execute",
        lambda _connection, _cursor, statement, *_: statements.append(statement),
    )
    monkeypatch.setattr("app.act_one.create_database_engine", lambda: engine)
    headers = participant_headers(members[3])
    for _ in range(2):
        response = client.post(preview_path(session_id), headers=headers, json=payload)
        assert response.status_code == 200
        assert response.json() == EXPECTED
        assert "credential" not in response.text
        assert "digest" not in response.text
    assert len(statements) == 2
    assert all(
        statement.lstrip().upper().startswith("SELECT ") for statement in statements
    )
    assert all("FOR UPDATE" not in statement.upper() for statement in statements)
    assert stored_state(engine, session_id) == before
    assert (
        client.get(snapshot_path(session_id), headers=headers).json() == started.json()
    )
    random.assert_not_called()


@pytest.mark.parametrize(
    "payload,clients,payroll,result",
    [
        ({"seo_team_grades": ["junior"]}, 40, "10", "-106.80"),
        (
            {"seo_team_grades": ["junior"], "advertising": None},
            40,
            "10",
            "-106.80",
        ),
        ({"seo_team_grades": []}, 22, "0", "-116.24"),
        (
            {
                "seo_team_grades": ["junior"],
                "advertising": {
                    "grade": "junior",
                    "roll": 11,
                    "advertising_clients": 0,
                },
            },
            40,
            "20",
            "-116.80",
        ),
    ],
)
def test_preview_without_advertising_or_with_zero_traffic_preserves_state(
    client, engine, prepared_team, monkeypatch, payload, clients, payroll, result
):
    session_id, members = prepared_team
    monkeypatch.setattr("app.act_one.secrets.randbelow", Mock(return_value=5))
    assert client.post(start_path(session_id)).status_code == 200
    before = stored_state(engine, session_id)
    response = client.post(
        preview_path(session_id), headers=participant_headers(members[3]), json=payload
    )
    assert response.status_code == 200
    data = response.json()
    assert data["paying_clients"]["clients_at_end"] == clients
    assert data["marketing"]["marketing_payroll"] == payroll
    assert data["marketing"]["advertising_clients"] == 0
    assert Decimal(data["marketing"]["advertising_budget"]) == 0
    assert data["pnl"]["result"] == result
    assert stored_state(engine, session_id) == before


def test_preview_checks_membership_and_cfo_before_phase(
    client, engine, prepared_team, payload
):
    session_id, members = prepared_team
    spectator = join_session(client, session_id, "Без роли")
    other_session = create_session(client)
    outsider = join_session(client, other_session, "Другая команда")
    path = preview_path(session_id)
    denied = [
        client.post(path, json=payload),  # Administrator JWT is not a participant.
        client.post(path, headers={"Authorization": "Bearer invalid"}, json=payload),
        client.post(path, headers=participant_headers(outsider), json=payload),
        client.post(
            preview_path(uuid4()), headers=participant_headers(members[3]), json=payload
        ),
        client.post(
            preview_path(other_session),
            headers=participant_headers(members[3]),
            json=payload,
        ),
    ]
    for response in denied:
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid credentials"}
        assert response.headers["WWW-Authenticate"] == "Bearer"
    for member in [*members[:3], spectator]:
        response = client.post(path, headers=participant_headers(member), json=payload)
        assert response.status_code == 403
        assert response.json() == {"detail": "Required role is not assigned"}
    cfo_headers = participant_headers(members[3])
    assert client.post(path, headers=cfo_headers, json=payload).status_code == 409
    assert stored_state(engine, session_id) is None
    assert client.post(start_path(session_id)).status_code == 200
    assert client.post(path, headers=cfo_headers, json=payload).status_code == 200
    assert (
        client.post(
            path, headers=participant_headers(members[0]), json=payload
        ).status_code
        == 403
    )


@pytest.mark.parametrize("phase", ["finished", "missing_state"])
def test_preview_rejects_wrong_phase_or_missing_state(
    client, engine, prepared_team, payload, phase
):
    session_id, members = prepared_team
    assert client.post(start_path(session_id)).status_code == 200
    with engine.begin() as connection:
        if phase == "finished":
            connection.execute(
                GameSession.__table__.update()
                .where(GameSession.id == UUID(session_id))
                .values(status=phase)
            )
        else:
            connection.execute(
                ActOneState.__table__.delete().where(
                    ActOneState.session_id == UUID(session_id)
                )
            )
    before = stored_state(engine, session_id)
    response = client.post(
        preview_path(session_id), headers=participant_headers(members[3]), json=payload
    )
    assert response.status_code == 409
    assert stored_state(engine, session_id) == before


def test_preview_query_error_is_sanitized(
    client, engine, prepared_team, payload, monkeypatch
):
    session_id, members = prepared_team
    assert client.post(start_path(session_id)).status_code == 200

    def fail_query(*_):
        raise OperationalError("private SQL sentinel", {}, Exception("private DSN"))

    event.listen(engine, "before_cursor_execute", fail_query)
    monkeypatch.setattr("app.act_one.create_database_engine", lambda: engine)
    response = client.post(
        preview_path(session_id), headers=participant_headers(members[3]), json=payload
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "Act one unavailable"}
    assert "sentinel" not in response.text
