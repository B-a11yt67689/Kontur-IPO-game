"""Session obligations and the cash flows attributable to one act."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.act_finances import FinanceSnapshot
from app.models import ActOneState, Loan

LOANS_PER_ACT = 2
LOAN_PRINCIPAL = Decimal("250.00")
ZERO = Decimal("0.00")


class LoanView(BaseModel):
    loan_id: UUID
    issued_act: int
    issued_at: AwareDatetime
    principal: Decimal
    due_act: int
    status: Literal["open", "overdue", "repaid"]
    overdue_since_act: int | None
    repaid_act: int | None
    repaid_at: AwareDatetime | None
    repayment_amount: Decimal | None


class LoanOperations(BaseModel):
    loans: list[LoanView]
    loan_proceeds: Decimal
    loan_repayments: Decimal
    remaining_issues: int

    def balance_after_financing(self, operating_balance: Decimal) -> Decimal:
        return operating_balance + self.loan_proceeds - self.loan_repayments


class FinanceView(FinanceSnapshot):
    loans: list[LoanView]
    loan_proceeds: Decimal
    loan_repayments: Decimal
    remaining_issues: int
    balance_after_financing: Decimal
    interest_free_bonus_available: bool


def starting_card_owner(session: Session, session_id: UUID) -> ActOneState:
    """The session draws its one starting card in act one."""
    return session.get_one(ActOneState, (session_id, 1))


def build_finance_view(
    session: Session, state: ActOneState, *, is_cfo: bool
) -> FinanceView | None:
    if state.finance_snapshot is None:
        return None
    fixed = FinanceSnapshot.model_validate(state.finance_snapshot)
    operations = read_loan_operations(session, state)
    starting_act = starting_card_owner(session, state.session_id)
    return FinanceView(
        **fixed.model_dump(),
        **operations.model_dump(),
        balance_after_financing=operations.balance_after_financing(
            fixed.balance_after_operations
        ),
        interest_free_bonus_available=(
            is_cfo
            and state.completed_at is None
            and starting_act.starting_roll == 10
            and starting_act.starting_bonus_available
        ),
    )


def read_loan_operations(session: Session, state: ActOneState) -> LoanOperations:
    """Read open obligations and current-act payments, as of the selected act."""
    act = state.act_number
    rows = session.scalars(
        select(Loan)
        .where(
            Loan.session_id == state.session_id,
            Loan.issued_act <= act,
            or_(Loan.repaid_act.is_(None), Loan.repaid_act >= act),
        )
        .order_by(Loan.issued_act, Loan.issued_at, Loan.loan_id)
    )
    loans = []
    proceeds = repayments = ZERO
    issues = 0
    for row in rows:
        if row.issued_act == act:
            issues += 1
            proceeds += row.principal
        paid = row.repaid_act == act
        if paid:
            repayments += row.repayment_amount
        overdue = row.overdue_since_act
        if overdue is not None and overdue > act:
            overdue = None
        loans.append(
            LoanView(
                loan_id=row.loan_id,
                issued_act=row.issued_act,
                issued_at=row.issued_at,
                principal=row.principal,
                due_act=row.due_act,
                status="repaid"
                if paid
                else "overdue"
                if overdue is not None
                else "open",
                overdue_since_act=overdue,
                repaid_act=row.repaid_act if paid else None,
                repaid_at=row.repaid_at if paid else None,
                repayment_amount=row.repayment_amount if paid else None,
            )
        )
    return LoanOperations(
        loans=loans,
        loan_proceeds=proceeds,
        loan_repayments=repayments,
        remaining_issues=LOANS_PER_ACT - issues,
    )


def issue_loan(session: Session, state: ActOneState, *, due_act: int) -> bool:
    """Issue one loan while the caller holds the session's command lock."""
    count = session.scalar(
        select(func.count())
        .select_from(Loan)
        .where(Loan.session_id == state.session_id, Loan.issued_act == state.act_number)
    )
    if count >= LOANS_PER_ACT:
        return False
    session.add(
        Loan(
            session_id=state.session_id,
            issued_act=state.act_number,
            principal=LOAN_PRINCIPAL,
            due_act=due_act,
        )
    )
    return True
