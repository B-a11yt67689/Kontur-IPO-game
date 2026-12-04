"""Key act state by session and act number, preserving existing snapshots."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0008_act_history"
down_revision = "0007_metric_positions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "act_one_states",
        sa.Column(
            "act_number", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
    )
    op.add_column(
        "act_one_states",
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column(
        "act_one_states", sa.Column("completed_at", sa.DateTime(timezone=True))
    )
    op.add_column("act_one_states", sa.Column("result", postgresql.JSONB()))
    op.add_column("act_one_states", sa.Column("marketing_decision", postgresql.JSONB()))

    op.create_check_constraint(
        "ck_act_one_states_act_number", "act_one_states", "act_number BETWEEN 1 AND 7"
    )
    op.create_check_constraint(
        "ck_act_one_states_version", "act_one_states", "version >= 1"
    )
    op.drop_constraint("act_one_states_pkey", "act_one_states", type_="primary")
    op.create_primary_key(
        "act_one_states_pkey", "act_one_states", ["session_id", "act_number"]
    )

    op.create_table(
        "game_commands",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("participant_id", sa.Uuid(), nullable=False),
        sa.Column("command_id", sa.Uuid(), nullable=False),
        sa.Column("request", postgresql.JSONB(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("session_id", "participant_id", "command_id"),
        sa.ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            name="fk_game_commands_participant",
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    # The old schema cannot represent later acts, closed results or decisions.
    op.create_check_constraint(
        "ck_act_one_states_downgrade_compatible",
        "act_one_states",
        "act_number = 1 AND completed_at IS NULL AND result IS NULL "
        "AND marketing_decision IS NULL",
    )
    # An accepted command must remain replayable across a failed downgrade.
    op.create_check_constraint(
        "ck_game_commands_downgrade_empty", "game_commands", sa.false()
    )
    op.drop_table("game_commands")
    op.drop_constraint("act_one_states_pkey", "act_one_states", type_="primary")
    op.create_primary_key("act_one_states_pkey", "act_one_states", ["session_id"])
    op.drop_column("act_one_states", "marketing_decision")
    op.drop_column("act_one_states", "result")
    op.drop_column("act_one_states", "completed_at")
    op.drop_column("act_one_states", "version")
    op.drop_column("act_one_states", "act_number")
