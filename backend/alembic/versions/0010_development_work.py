"""Store assignments, experiment history and debt assessment per act."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0010_development_work"
down_revision = "0009_strategy_tracks"
branch_labels = None
depends_on = None

_TABLE = "act_one_states"
_SHAPE = "ck_act_one_states_development_work_object"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("development_work", postgresql.JSONB()))
    op.create_check_constraint(
        _SHAPE, _TABLE, "jsonb_typeof(development_work) = 'object'"
    )


def downgrade() -> None:
    guard = "ck_act_one_states_development_work_downgrade"
    op.create_check_constraint(guard, _TABLE, "development_work IS NULL")
    op.drop_constraint(guard, _TABLE, type_="check")
    op.drop_constraint(_SHAPE, _TABLE, type_="check")
    op.drop_column(_TABLE, "development_work")
