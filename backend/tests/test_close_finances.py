"""Financial closure, recovery of historical results, races and failed commits."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.database import create_database_engine, transaction
from app.main import app
from app.models import ActOneState, GameCommand, GameSession
from tests.test_act_finances import command, state
from tests.test_act_finances import finance_table as finance_table
from tests.test_act_one_start import _valid_state_values


@pytest.fixture
def engine(migrated_database):
    database = create_database_engine(migrated_database)
    try:
        yield database
    finally:
        database.dispose()


def prepare(team):
    confirmation = command(
        team, "cmo", "confirm_marketing", 1, hire_seo=True, advertising_clients=750
    )
    assert confirmation.status_code == 200, confirmation.text
    assert command(team, "cfo", "prepare_finances", 2).status_code == 200


@pytest.mark.parametrize(
    ("opening_balance", "borrow", "pay", "closing_balance", "status", "value"),
    [
        ("675.00", True, False, "759.30", "completed", "2050"),
        ("675.00", True, True, "459.30", "completed", "1450"),
        ("65.70", False, False, "-100.00", "bankrupt", "350"),
        ("65.70", True, False, "150.00", "completed", "850"),
        ("165.70", False, False, "0.00", "completed", "550"),
    ],
)
def test_close_uses_final_balance_for_bankruptcy_and_valuation(
    finance_table, engine, opening_balance, borrow, pay, closing_balance, status, value
):
    admin, team, _, _ = finance_table
    with transaction(engine) as session:
        session.get(ActOneState, (team.session_id, 1)).balance = Decimal(
            opening_balance
        )
    prepare(team)
    version = 3
    if borrow:
        assert command(team, "cfo", "take_loan", version).status_code == 200
        version += 1
    if pay:
        loan_id = state(team)["finance"]["loans"][0]["loan_id"]
        payment = command(
            team,
            "cfo",
            "repay_loan",
            version,
            loan_id=loan_id,
            use_interest_free_bonus=False,
        )
        assert payment.status_code == 200, payment.text
        version += 1
    frozen = state(team)["finance"]
    for extra in ("status", "act_number", "loans", "balance_at_end", "valuation"):
        assert (
            command(team, "cfo", "close_act", version, **{extra: 1}).status_code == 422
        )
    closed = command(team, "cfo", "close_act", version)
    assert closed.status_code == 200, closed.text
    phase = f"act_one_{status}"
    assert closed.json()["phase"] == phase
    with TestClient(app, headers=team.actors["cto"].headers) as reader:
        result = reader.get(f"{team.act_path}/result").json()
        restored = reader.get(f"/sessions/{team.session_id}/state").json()
        assert reader.get(team.act_path).json() == restored["act"]
    assert admin.post(f"{team.act_path}/start").json() == restored["act"]
    assert restored["phase"] == phase and restored["available_actions"] == [
        "view_result"
    ]
    assert restored["result"] == result and result["status"] == status
    assert result["clients_at_end"] == 85 and result["gross_revenue"] == "193.80"
    for name in (
        "pnl",
        "balance_after_operations",
        "loans",
        "loan_proceeds",
        "loan_repayments",
    ):
        assert result[name] == frozen[name]
    assert (
        result["balance_at_end"] == frozen["balance_after_financing"] == closing_balance
    )
    assert result["valuation"]["value_dollars"] == value
    closed_state = state(team)
    for action in ("close_act", "take_loan", "prepare_finances"):
        assert command(team, "cfo", action, version + 1).status_code == 409
    assert state(team) == closed_state


def test_close_and_issue_cannot_both_commit_same_version(finance_table):
    _, team, _, _ = finance_table
    prepare(team)
    with ThreadPoolExecutor(2) as pool:
        issue = pool.submit(command, team, "cfo", "take_loan", 3)
        close = pool.submit(command, team, "cfo", "close_act", 3)
        issued, closed = issue.result(), close.result()
    assert sorted([issued.status_code, closed.status_code]) == [200, 409]
    loser = issued if closed.status_code == 200 else closed
    assert (
        loser.json()["code"] == "stale_version" and loser.json()["current_version"] == 4
    )
    latest = state(team)
    if issued.status_code == 200:
        assert latest["phase"] == "act_one_finance" and latest["result"] is None
        assert len(latest["finance"]["loans"]) == 1
    else:
        assert (
            latest["phase"] == "act_one_completed" and latest["result"]["loans"] == []
        )


def test_failed_commit_preserves_receipts_and_neighbor_legacy_result(
    finance_table, engine, monkeypatch
):
    _, team, legacy, _ = finance_table
    prepare(team)
    before = state(team)
    old_id = uuid4()
    old_receipt = dict(
        command_id=str(old_id),
        action="close_act",
        applied=True,
        version=3,
        phase="act_one_completed",
    )
    old_result = dict(
        session_id=str(legacy.session_id),
        act_number=1,
        status="completed",
        completed_at="2026-01-01T00:00:00Z",
        clients_at_end=85,
        gross_revenue="193.80",
        advertising_budget="97.50",
        total_cogs="102.00",
        operating_costs="160",
        operating_result="-165.70",
        balance_at_start="675.00",
        balance_at_end="509.30",
    )
    with transaction(engine) as session:
        session.get(GameSession, legacy.session_id).status = "act_one_completed"
        session.add(
            ActOneState(
                **_valid_state_values(legacy.session_id),
                version=3,
                result=old_result,
                completed_at=datetime.fromisoformat(old_result["completed_at"]),
            )
        )
        session.add(
            GameCommand(
                session_id=legacy.session_id,
                participant_id=legacy.members["cfo"]["id"],
                command_id=old_id,
                request=dict(
                    command_id=str(old_id), expected_version=2, action="close_act"
                ),
                response=old_receipt,
            )
        )
    legacy_before = state(legacy)
    assert legacy_before["result"] == old_result and legacy_before["finance"] is None
    assert legacy.actors["people"].get(f"{legacy.act_path}/result").json() == old_result
    assert (
        command(legacy, "cfo", "close_act", 2, command_id=old_id).json() == old_receipt
    )

    publish = AsyncMock()
    monkeypatch.setattr(app.state.lobby_hub, "publish", publish)
    key = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text("""
            CREATE FUNCTION ipo068_reject_close() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'commit rejected'; END; $$
        """)
        )
        connection.execute(
            text("""
            CREATE CONSTRAINT TRIGGER ipo068_reject AFTER INSERT ON game_commands
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
            WHEN (NEW.request->>'action' = 'close_act')
            EXECUTE FUNCTION ipo068_reject_close()
        """)
        )
    try:
        rejected = command(team, "cfo", "close_act", 3, command_id=key)
        assert rejected.status_code == 503
        publish.assert_not_awaited()
        assert state(team) == before
        assert (
            team.actors["cfo"].get(f"{team.act_path}/result").json()["code"]
            == "act_result_pending"
        )
        with transaction(engine) as session:
            assert (
                session.scalar(select(GameCommand).where(GameCommand.command_id == key))
                is None
            )
            assert session.get(ActOneState, (team.session_id, 1)).completed_at is None
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP TRIGGER ipo068_reject ON game_commands"))
            connection.execute(text("DROP FUNCTION ipo068_reject_close()"))
    assert command(team, "cfo", "close_act", 3, command_id=key).status_code == 200
    publish.assert_awaited_once_with(UUID(team.session_id))
    assert state(legacy) == legacy_before
