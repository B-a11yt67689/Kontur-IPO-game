"""CFO repayment commands, one-use card and the end-of-act deadline."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.act_one_conflict import ActOneConflict
from app.database import create_database_engine, transaction
from app.loan_ledger import build_finance_view, read_loan_operations
from app.loan_repayment import mark_overdue_at_close, repay_loan
from app.main import app
from app.models import ActOneState, GameSession
from tests.test_act_finances import command, state
from tests.test_act_one_end_to_end import _prepare_team
from tests.test_act_one_start import _valid_state_values


@pytest.fixture
def create_table(migrated_database, admin_headers, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_database)
    engine = create_database_engine(migrated_database)
    with ExitStack() as resources:
        resources.callback(engine.dispose)
        admin = resources.enter_context(TestClient(app, headers=admin_headers))

        def create(roll=10, *, opening_balance=None):
            monkeypatch.setattr(
                "app.act_one.secrets.randbelow", lambda n: roll - 1 if n == 10 else 10
            )
            team = _prepare_team(admin, resources, "Платежи")

            def cleanup():
                with engine.begin() as connection:
                    connection.execute(
                        delete(GameSession).where(GameSession.id == team.session_id)
                    )

            resources.callback(cleanup)
            assert admin.post(f"{team.act_path}/start").status_code == 200
            if opening_balance is not None:
                with transaction(engine) as session:
                    first = session.get(ActOneState, (team.session_id, 1))
                    first.balance = opening_balance
            return team

        yield create


def prepare_with_loan(team):
    confirmation = command(
        team, "cmo", "confirm_marketing", 1, hire_seo=True, advertising_clients=750
    )
    assert confirmation.status_code == 200, confirmation.text
    assert command(team, "cfo", "prepare_finances", 2).status_code == 200
    assert command(team, "cfo", "take_loan", 3).status_code == 200
    return state(team)["finance"]["loans"][0]["loan_id"]


def pay(team, version, loan_id, *, bonus=False, role="cfo", **fields):
    return command(
        team,
        role,
        "repay_loan",
        version,
        loan_id=loan_id,
        use_interest_free_bonus=bonus,
        **fields,
    )


@pytest.mark.parametrize(("bonus", "balance"), [(False, "459.30"), (True, "509.30")])
def test_payment_and_replay(create_table, bonus, balance):
    team = create_table()
    assert (
        pay(team, 1, str(uuid4()), bonus=True).json()["code"]
        == "finance_phase_required"
    )
    loan_id = prepare_with_loan(team)
    before = state(team)
    assert "repay_loan" in before["available_actions"]
    assert Decimal(before["finance"]["balance_after_financing"]) == Decimal("759.30")
    assert pay(team, 4, loan_id, bonus=True, role="cto").status_code == 403
    for extra in ({"amount": 1}, {"principal": 250}):
        assert pay(team, 4, loan_id, **extra).status_code == 422
    assert pay(team, 4, loan_id, bonus=1).status_code == 422
    assert command(team, "cfo", "repay_loan", 4, loan_id=loan_id).status_code == 422
    assert pay(team, 4, str(uuid4()), bonus=True).json()["code"] == "loan_unavailable"
    assert state(team) == before

    keys = [uuid4(), uuid4()]
    with ThreadPoolExecutor(max_workers=2) as workers:
        receipts = list(
            workers.map(
                lambda key: pay(team, 4, loan_id, bonus=bonus, command_id=key), keys
            )
        )
    assert sorted(response.status_code for response in receipts) == [200, 409]
    key, receipt = next(
        (key, response)
        for key, response in zip(keys, receipts, strict=True)
        if response.status_code == 200
    )
    assert pay(team, 4, loan_id, bonus=bonus, command_id=key).json() == receipt.json()
    assert pay(team, 5, loan_id, bonus=True).json()["code"] == "loan_unavailable"
    after = state(team)
    finance = after["finance"]
    assert after["version"] == 5
    assert "repay_loan" not in after["available_actions"]
    assert finance["pnl"] == before["finance"]["pnl"]
    assert finance["interest_free_bonus_available"] is (not bonus)
    assert after["act"]["starting_bonus"]["available"] is (not bonus)
    assert Decimal(finance["balance_after_financing"]) == Decimal(balance)
    (loan,) = finance["loans"]
    assert loan["status"] == "repaid" and loan["repaid_act"] == 1
    assert loan["due_act"] == 2 and loan["overdue_since_act"] is None
    assert datetime.fromisoformat(loan["repaid_at"]).utcoffset() is not None
    assert Decimal(loan["repayment_amount"]) == (250 if bonus else 300)
    assert finance["loan_repayments"] == loan["repayment_amount"]
    assert finance["remaining_issues"] == 1
    assert command(team, "cfo", "close_act", 5).status_code == 200
    assert pay(team, 6, loan_id, bonus=True).status_code == 409
    assert pay(team, 4, loan_id, bonus=bonus, command_id=key).json() == receipt.json()


def test_foreign_id_wrong_card_and_insufficient_cash(create_table):
    low = create_table(opening_balance=Decimal("100.00"))
    own = prepare_with_loan(low)
    other = create_table(roll=6)
    foreign = prepare_with_loan(other)
    before_low, before_other = state(low), state(other)
    assert pay(low, 4, foreign, bonus=True).json()["code"] == "loan_unavailable"
    assert pay(low, 4, own, bonus=True).json()["code"] == "insufficient_funds"
    assert (
        pay(other, 4, foreign, bonus=True).json()["code"]
        == "interest_free_bonus_unavailable"
    )
    assert state(low) == before_low and state(other) == before_other
    assert "repay_loan" not in before_low["available_actions"]


def test_concurrent_payments_cannot_spend_one_card_twice(create_table):
    team = create_table()
    prepare_with_loan(team)
    assert command(team, "cfo", "take_loan", 4).status_code == 200
    ids = [row["loan_id"] for row in state(team)["finance"]["loans"]]
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(lambda key: pay(team, 5, key, bonus=True), ids))
    assert sorted(response.status_code for response in responses) == [200, 409]
    current = state(team)
    assert current["version"] == 6
    finance = current["finance"]
    assert Decimal(finance["loan_repayments"]) == 250
    assert not finance["interest_free_bonus_available"]
    (unpaid,) = [row for row in finance["loans"] if row["status"] == "open"]
    retry = pay(team, 6, unpaid["loan_id"], bonus=True)
    assert retry.json()["code"] == "interest_free_bonus_unavailable"
    assert state(team) == current
    assert command(team, "cfo", "take_loan", 6).json()["code"] == "loan_limit_reached"


def test_overdue_is_recorded_at_close_and_retained_on_late_payment(
    migrated_database, create_table
):
    team = create_table()
    first_id = UUID(prepare_with_loan(team))
    assert command(team, "cfo", "take_loan", 4).status_code == 200
    loans = state(team)["finance"]["loans"]
    (late_id,) = [
        UUID(row["loan_id"]) for row in loans if UUID(row["loan_id"]) != first_id
    ]
    engine = create_database_engine(migrated_database)
    try:
        with transaction(engine) as session:
            first = session.get(ActOneState, (team.session_id, 1))
            mark_overdue_at_close(session, first)
            second, third = [
                ActOneState(
                    **(_valid_state_values(team.session_id) | {"starting_roll": 10}),
                    act_number=n,
                    finance_snapshot=first.finance_snapshot | {"act_number": n},
                )
                for n in (2, 3)
            ]
            session.add_all([second, third])
            assert all(
                row.status == "open"
                for row in read_loan_operations(session, second).loans
            )
            repay_loan(session, second, first_id, use_interest_free_bonus=False)
            mark_overdue_at_close(session, second)
            at_close = {
                row.loan_id: row for row in read_loan_operations(session, second).loans
            }
            assert at_close[first_id].status == "repaid"
            assert at_close[first_id].overdue_since_act is None
            assert at_close[late_id].status == "overdue"
            assert at_close[late_id].overdue_since_act == 2
            repay_loan(session, third, late_id, use_interest_free_bonus=True)
            mark_overdue_at_close(session, third)
            (late,) = read_loan_operations(session, third).loans
            assert late.status == "repaid" and late.overdue_since_act == 2
            assert late.repaid_act == 3 and late.repaid_at is not None
            assert late.repayment_amount == 250
    finally:
        engine.dispose()


def test_interest_free_card_is_spent_once_across_acts(migrated_database, create_table):
    team = create_table()
    discounted_id = UUID(prepare_with_loan(team))
    assert command(team, "cfo", "take_loan", 4).status_code == 200
    (remaining_id,) = [
        UUID(row["loan_id"])
        for row in state(team)["finance"]["loans"]
        if UUID(row["loan_id"]) != discounted_id
    ]
    assert command(team, "cfo", "close_act", 5).status_code == 200
    engine = create_database_engine(migrated_database)
    try:
        with transaction(engine) as session:
            first = session.get(ActOneState, (team.session_id, 1))
            next_acts = [
                ActOneState(
                    **(_valid_state_values(team.session_id) | {"starting_roll": roll}),
                    act_number=n,
                    finance_snapshot=first.finance_snapshot | {"act_number": n},
                )
                for n, roll in [(2, 4), (3, 10)]
            ]
            session.add_all(next_acts)
            second = next_acts[0]
            assert build_finance_view(
                session, second, is_cfo=True
            ).interest_free_bonus_available
            repay_loan(session, second, discounted_id, use_interest_free_bonus=True)
            assert not first.starting_bonus_available
            mark_overdue_at_close(session, second)
        with transaction(engine) as session:
            third = session.get(ActOneState, (team.session_id, 3))
            before = build_finance_view(session, third, is_cfo=True)
            assert not before.interest_free_bonus_available
            with pytest.raises(ActOneConflict) as denied:
                repay_loan(session, third, remaining_id, use_interest_free_bonus=True)
            assert denied.value.code == "interest_free_bonus_unavailable"
            assert build_finance_view(session, third, is_cfo=True) == before
            repay_loan(session, third, remaining_id, use_interest_free_bonus=False)
            after = build_finance_view(session, third, is_cfo=True)
            assert after.loan_repayments == 300
            assert after.balance_after_financing == before.balance_after_financing - 300
    finally:
        engine.dispose()
