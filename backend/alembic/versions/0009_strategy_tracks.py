"""Persist strategy tracks and the development and marketing rosters."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0009_strategy_tracks"
down_revision = "0008_act_history"
branch_labels = None
depends_on = None

_TABLE = "act_one_states"
_PREFIX = "ck_act_one_states_"
_LEVEL_MAXIMUMS = {
    "reputation_level": 9,
    "process_level": 6,
    "advertising_level": 8,
    "infrastructure_level": 3,
}


def upgrade() -> None:
    for column, maximum in _LEVEL_MAXIMUMS.items():
        op.add_column(
            _TABLE, sa.Column(column, sa.Integer(), nullable=False, server_default="0")
        )
        op.create_check_constraint(
            _PREFIX + column, _TABLE, f"{column} BETWEEN 0 AND {maximum}"
        )
    op.add_column(_TABLE, sa.Column("development_team_ids", postgresql.JSONB()))
    op.add_column(_TABLE, sa.Column("marketing_roster", postgresql.JSONB()))
    op.create_check_constraint(
        _PREFIX + "team_ids_array",
        _TABLE,
        "CASE WHEN development_team_ids IS NULL THEN TRUE "
        "WHEN jsonb_typeof(development_team_ids) = 'array' AND "
        "jsonb_typeof(hired_development_team_grades) = 'array' THEN "
        "jsonb_array_length(development_team_ids) = "
        "jsonb_array_length(hired_development_team_grades) ELSE FALSE END",
    )
    op.create_check_constraint(
        _PREFIX + "marketing_roster_object",
        _TABLE,
        "jsonb_typeof(marketing_roster) = 'object'",
    )
    op.drop_constraint(_PREFIX + "hiring_level", _TABLE, type_="check")
    op.drop_constraint(_PREFIX + "hiring_capacity", _TABLE, type_="check")
    op.create_check_constraint(
        _PREFIX + "hiring_level", _TABLE, "hiring_level BETWEEN 0 AND 9"
    )
    op.create_check_constraint(
        _PREFIX + "hiring_capacity",
        _TABLE,
        "hiring_capacity = (ARRAY[2,3,4,5,5,6,6,7,7,8])[hiring_level + 1]",
    )


def downgrade() -> None:
    # Validate the existing data before dropping any representations.
    compatibility = _PREFIX + "strategy_downgrade_compatible"
    op.create_check_constraint(
        compatibility,
        _TABLE,
        "hiring_level <= 1 AND reputation_level = 0 AND process_level = 0 "
        "AND advertising_level = 0 AND infrastructure_level = 0 "
        "AND development_team_ids IS NULL AND marketing_roster IS NULL",
    )
    op.drop_constraint(_PREFIX + "hiring_level", _TABLE, type_="check")
    op.drop_constraint(_PREFIX + "hiring_capacity", _TABLE, type_="check")
    op.create_check_constraint(
        _PREFIX + "hiring_level", _TABLE, "hiring_level BETWEEN 0 AND 1"
    )
    op.create_check_constraint(
        _PREFIX + "hiring_capacity",
        _TABLE,
        "(hiring_level = 0 AND hiring_capacity = 2) OR "
        "(hiring_level = 1 AND hiring_capacity = 3)",
    )
    op.drop_constraint(compatibility, _TABLE, type_="check")
    op.drop_constraint(_PREFIX + "team_ids_array", _TABLE, type_="check")
    op.drop_constraint(_PREFIX + "marketing_roster_object", _TABLE, type_="check")
    op.drop_column(_TABLE, "marketing_roster")
    op.drop_column(_TABLE, "development_team_ids")
    for column in _LEVEL_MAXIMUMS:
        op.drop_constraint(_PREFIX + column, _TABLE, type_="check")
        op.drop_column(_TABLE, column)
