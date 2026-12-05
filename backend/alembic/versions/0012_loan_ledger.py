"""Keep session loan obligations and their eventual repayment."""

import sqlalchemy as sa

from alembic import op

revision = "0012_loan_ledger"
down_revision = "0011_finance_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "loans",
        sa.Column(
            "loan_id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("issued_act", sa.Integer(), nullable=False),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("principal", sa.Numeric(10, 2), nullable=False),
        sa.Column("due_act", sa.Integer(), nullable=False),
        sa.Column("overdue_since_act", sa.Integer()),
        sa.Column("repaid_act", sa.Integer()),
        sa.Column("repaid_at", sa.DateTime(timezone=True)),
        sa.Column("repayment_amount", sa.Numeric(10, 2)),
        sa.ForeignKeyConstraint(
            ["session_id", "issued_act"],
            ["act_one_states.session_id", "act_one_states.act_number"],
            name="fk_loans_issued_act",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "repaid_act"],
            ["act_one_states.session_id", "act_one_states.act_number"],
            name="fk_loans_repaid_act",
        ),
        sa.CheckConstraint("principal = 250", name="ck_loans_principal"),
        sa.CheckConstraint("due_act >= issued_act", name="ck_loans_due_act"),
        sa.CheckConstraint(
            "overdue_since_act >= due_act", name="ck_loans_overdue_since_act"
        ),
        sa.CheckConstraint(
            "(repaid_act IS NULL AND repaid_at IS NULL AND repayment_amount IS NULL) "
            "OR (repaid_act IS NOT NULL AND repaid_at IS NOT NULL "
            "AND repayment_amount IS NOT NULL AND repaid_act >= issued_act "
            "AND repayment_amount IN (250, 300))",
            name="ck_loans_repayment",
        ),
    )
    op.create_index("ix_loans_session_id", "loans", ["session_id"])


def downgrade() -> None:
    # PostgreSQL checks existing rows under the same DDL lock as the drop.
    op.create_check_constraint("ck_loans_downgrade_empty", "loans", sa.false())
    op.drop_table("loans")
