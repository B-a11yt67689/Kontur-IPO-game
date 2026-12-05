"""Full loan repayments and the overdue record made when an act closes."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.act_one_conflict import ActOneConflict
from app.loan_ledger import (
    LOAN_PRINCIPAL,
    FinanceView,
    build_finance_view,
    starting_card_owner,
)
from app.models import ActOneState, Loan

REGULAR_REPAYMENT = Decimal("300.00")


def _payment_amount(use_interest_free_bonus: bool) -> Decimal:
    return LOAN_PRINCIPAL if use_interest_free_bonus else REGULAR_REPAYMENT


def can_repay_loan(finance: FinanceView) -> bool:
    cheapest = _payment_amount(finance.interest_free_bonus_available)
    return finance.balance_after_financing >= cheapest and any(
        loan.status != "repaid" for loan in finance.loans
    )


def repay_loan(
    session: Session,
    state: ActOneState,
    loan_id: UUID,
    *,
    use_interest_free_bonus: bool,
) -> None:
    """Apply the CFO's repayment while the command holds the game session lock."""
    loan = session.scalar(
        select(Loan).where(
            Loan.loan_id == loan_id,
            Loan.session_id == state.session_id,
            Loan.issued_act <= state.act_number,
            Loan.repaid_act.is_(None),
        )
    )
    if loan is None:
        raise ActOneConflict("loan_unavailable", "No open loan with that ID")
    finance = build_finance_view(session, state, is_cfo=True)
    if finance is None:
        raise ActOneConflict("finance_phase_required", "Financial phase required")
    if use_interest_free_bonus and not finance.interest_free_bonus_available:
        raise ActOneConflict(
            "interest_free_bonus_unavailable", "Interest-free repayment unavailable"
        )
    amount = _payment_amount(use_interest_free_bonus)
    if finance.balance_after_financing < amount:
        raise ActOneConflict("insufficient_funds", "Insufficient funds for repayment")

    loan.repaid_act = state.act_number
    loan.repaid_at = datetime.now(UTC)
    loan.repayment_amount = amount
    if use_interest_free_bonus:
        starting_card_owner(session, state.session_id).starting_bonus_available = False


def mark_overdue_at_close(session: Session, state: ActOneState) -> None:
    """Closing the due act is the last opportunity for an on-time payment."""
    session.execute(
        update(Loan)
        .where(
            Loan.session_id == state.session_id,
            Loan.due_act <= state.act_number,
            Loan.repaid_act.is_(None),
            Loan.overdue_since_act.is_(None),
        )
        .values(overdue_since_act=Loan.due_act)
    )
