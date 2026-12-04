"""Keep the operating inputs and P&L fixed at financial preparation."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0011_finance_snapshot"
down_revision = "0010_development_work"
branch_labels = None
depends_on = None

_TABLE = "act_one_states"
_SHAPE = "ck_act_one_states_finance_snapshot_object"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("finance_snapshot", postgresql.JSONB()))
    op.create_check_constraint(
        _SHAPE, _TABLE, "jsonb_typeof(finance_snapshot) = 'object'"
    )


def downgrade() -> None:
    guard = "ck_act_one_states_finance_snapshot_downgrade"
    op.create_check_constraint(guard, _TABLE, "finance_snapshot IS NULL")
    op.drop_constraint(guard, _TABLE, type_="check")
    op.drop_constraint(_SHAPE, _TABLE, type_="check")
    op.drop_column(_TABLE, "finance_snapshot")
