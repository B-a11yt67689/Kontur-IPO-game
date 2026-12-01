"""Initialize the five product metric positions for existing and new acts."""

import sqlalchemy as sa

from alembic import op

revision = "0007_metric_positions"
down_revision = "0006_act_one_states"
branch_labels = None
depends_on = None

POSITION_COLUMNS = (
    "orders_per_client_position",
    "average_price_position",
    "payment_conversion_position",
    "retention_position",
    "virality_position",
)


def upgrade() -> None:
    for column in POSITION_COLUMNS:
        op.add_column(
            "act_one_states",
            sa.Column(
                column, sa.Integer(), nullable=False, server_default=sa.text("1")
            ),
        )
        op.create_check_constraint(
            f"ck_act_one_states_{column}",
            "act_one_states",
            f"{column} BETWEEN 1 AND 20",
        )


def downgrade() -> None:
    for column in POSITION_COLUMNS:
        op.drop_column("act_one_states", column)
