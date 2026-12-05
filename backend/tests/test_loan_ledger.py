"""Loan issuance, historical cash flows and the protected ledger migration."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.database import create_database_engine, transaction
from app.loan_ledger import build_finance_view, issue_loan, read_loan_operations
from app.main import app
from app.models import ActOneState, GameSession, Loan
from tests.test_act_one_end_to_end import _prepare_team
from tests.test_act_one_start import _valid_state_values


def test_cfo_issues_loans_and_reconnects(migrated_database, admin_headers, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    monkeypatch.setattr("app.act_one.secrets.randbelow", Mock(side_effect=[5, 10]))
    with ExitStack() as resources:
        admin = resources.enter_context(TestClient(app, headers=admin_headers))
        team = _prepare_team(admin, resources, "Кредиты")
        other = _prepare_team(admin, resources, "Другой стол")
        engine = create_database_engine(migrated_database)
        resources.callback(engine.dispose)

        def cleanup():
            with engine.begin() as connection:
                connection.execute(
                    delete(GameSession).where(
                        GameSession.id.in_([team.session_id, other.session_id])
                    )
                )

        resources.callback(cleanup)
        path = f"/sessions/{team.session_id}/state"
        cfo = team.actors["cfo"]

        def read():
            response = cfo.get(path)
            assert response.status_code == 200, response.text
            return response.json()

        def send(actor, version, action="take_loan", key=None, **fields):
            return actor.post(
                f"{team.act_path}/commands",
                json={
                    "action": action,
                    "command_id": key or str(uuid4()),
                    "expected_version": version,
                    **fields,
                },
            )

        assert admin.post(f"{team.act_path}/start").status_code == 200
        assert send(cfo, 1).status_code == 409
        assert (
            send(
                team.actors["cmo"],
                1,
                "confirm_marketing",
                hire_seo=True,
                advertising_clients=750,
            ).status_code
            == 200
        )
        assert send(cfo, 2, "prepare_finances").status_code == 200
        assert send(other.actors["cfo"], 3).status_code == 401
        assert send(team.actors["people"], 3).status_code == 403
        assert send(cfo, 3, principal=250).status_code == 422

        before = read()["finance"]
        assert Decimal(before["balance_after_financing"]) == Decimal("509.30")
        assert before["remaining_issues"] == 2 and before["loans"] == []
        key = str(uuid4())
        # Commit an issuance after GET has read its version but before it reads loans.
        receipts = []

        def interleave(session, state, *, is_cfo):
            receipts.append(send(cfo, 3, key=key))
            return build_finance_view(session, state, is_cfo=is_cfo)

        with monkeypatch.context() as patch:
            patch.setattr("app.session_view.build_finance_view", interleave)
            concurrent = read()
        assert concurrent["version"] == 3 and concurrent["finance"] == before
        (first,) = receipts
        assert first.status_code == 200, first.text
        current = read()
        assert current["finance"]["remaining_issues"] == 1
        assert Decimal(current["finance"]["balance_after_financing"]) == Decimal(
            "759.30"
        )
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: send(cfo, 4), range(2)))
        assert sorted(r.status_code for r in results) == [200, 409]
        assert (
            next(r for r in results if r.status_code == 409).json()["code"]
            == "stale_version"
        )
        assert send(cfo, 5).json()["code"] == "loan_limit_reached"
        assert send(cfo, 3, key=key).json() == first.json()
        assert send(cfo, 5, key=key).json()["code"] == "command_id_reused"

        returned = resources.enter_context(TestClient(app, headers=cfo.headers))
        state = returned.get(path).json()
        assert state["version"] == 5
        assert "take_loan" not in state["available_actions"]
        finance = state["finance"]
        assert Decimal(finance["balance_after_financing"]) == Decimal("1009.30")
        assert finance["pnl"] == before["pnl"] and finance["inputs"] == before["inputs"]
        assert finance["remaining_issues"] == 0
        assert Decimal(finance["loan_proceeds"]) == 500
        assert Decimal(finance["loan_repayments"]) == 0
        loans = finance["loans"]
        assert len({UUID(loan["loan_id"]) for loan in loans}) == len(loans) == 2
        assert all(loan["status"] == "open" and loan["due_act"] == 2 for loan in loans)
        assert send(cfo, 5, "close_act").status_code == 200
        assert send(cfo, 6).status_code == 409


def test_cash_flows_for_previous_and_current_acts(migrated_database):
    engine = create_database_engine(migrated_database)
    session_id = uuid4()
    try:
        with transaction(engine) as session:
            session.add(GameSession(id=session_id, name="История"))
            session.flush()
            first, second = [
                ActOneState(**_valid_state_values(session_id), act_number=i)
                for i in (1, 2)
            ]
            session.add_all([first, second])
            session.flush()
            assert issue_loan(session, first, due_act=2)
            assert issue_loan(session, first, due_act=2)
            loans = session.scalars(
                select(Loan).where(Loan.session_id == session_id)
            ).all()
            for loan, act in zip(loans, (1, 2), strict=True):
                loan.repaid_act = act
                loan.repaid_at = datetime.now(UTC)
                loan.repayment_amount = Decimal("300")
            assert not issue_loan(session, first, due_act=2)
            assert issue_loan(session, second, due_act=3)
            now = read_loan_operations(session, second)
            assert (now.loan_proceeds, now.loan_repayments, now.remaining_issues) == (
                250,
                300,
                1,
            )
            assert {row.loan_id for row in now.loans if row.status == "repaid"} == {
                loans[1].loan_id
            }
            prior = read_loan_operations(session, first)
            assert prior.loan_proceeds == 500 and prior.loan_repayments == 300
            assert {row.loan_id for row in prior.loans if row.status == "open"} == {
                loans[1].loan_id
            }
    finally:
        with engine.begin() as connection:
            connection.execute(delete(GameSession).where(GameSession.id == session_id))
        engine.dispose()


def test_ledger_migration_preserves_legacy_acts_and_refuses_data_loss(
    migrated_database,
):
    engine = create_database_engine(migrated_database)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    active, closed = uuid4(), uuid4()
    legacy_result = {"status": "completed", "balance_at_end": "509.30"}
    try:
        command.downgrade(config, "0011_finance_snapshot")
        with transaction(engine) as session:
            for key, status in [(active, "act_one"), (closed, "act_one_completed")]:
                session.add(GameSession(id=key, name="Legacy", status=status))
                session.flush()
                session.add(
                    ActOneState(
                        **_valid_state_values(key),
                        result=legacy_result if key == closed else None,
                    )
                )
        command.upgrade(config, "head")
        with transaction(engine) as session:
            assert not session.scalars(select(Loan)).all()
            assert session.get(ActOneState, (closed, 1)).result == legacy_result
            assert issue_loan(session, session.get(ActOneState, (active, 1)), due_act=2)
        with pytest.raises(IntegrityError) as refused:
            command.downgrade(config, "0011_finance_snapshot")
        assert refused.value.orig.diag.constraint_name == "ck_loans_downgrade_empty"
        with transaction(engine) as session:
            assert (
                session.scalar(select(Loan.principal).where(Loan.session_id == active))
                == 250
            )
            assert (
                session.scalar(text("SELECT version_num FROM alembic_version"))
                == "0012_loan_ledger"
            )
        with pytest.raises(IntegrityError) as invalid, transaction(engine) as session:
            session.add(Loan(session_id=closed, issued_act=2, principal=250, due_act=3))
        assert invalid.value.orig.diag.constraint_name == "fk_loans_issued_act"
    finally:
        with engine.begin() as connection:
            connection.execute(
                delete(GameSession).where(GameSession.id.in_([active, closed]))
            )
        command.upgrade(config, "head")
        engine.dispose()
