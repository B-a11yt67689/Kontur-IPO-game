"""Provisional persistence model: one game session represents one team."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedColumn, mapped_column


class Base(DeclarativeBase):
    pass


class GameSession(Base):
    __tablename__ = "game_sessions"
    __table_args__ = (
        CheckConstraint(
            "char_length(name) <= 255", name="ck_game_sessions_name_length"
        ),
        ForeignKeyConstraint(
            ["id", "captain_participant_id"],
            ["participants.session_id", "participants.id"],
            name="fk_game_sessions_captain_participant",
            use_alter=True,
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'lobby'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    captain_participant_id: Mapped[UUID | None] = mapped_column(Uuid)


class Participant(Base):
    __tablename__ = "participants"
    __table_args__ = (
        CheckConstraint(
            "char_length(display_name) <= 255",
            name="ck_participants_display_name_length",
        ),
        CheckConstraint(
            "char_length(credential_digest) = 64",
            name="ck_participants_credential_digest_length",
        ),
        UniqueConstraint("session_id", "id", name="uq_participants_session_id_id"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    credential_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class RoleAssignment(Base):
    __tablename__ = "role_assignments"
    __table_args__ = (
        CheckConstraint(
            "role_code IN ('cto', 'cmo', 'people', 'cfo')",
            name="ck_role_assignments_role_code",
        ),
        UniqueConstraint(
            "session_id", "participant_id", name="uq_role_assignments_participant"
        ),
        ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            name="fk_role_assignments_participant",
            ondelete="CASCADE",
        ),
    )

    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    role_code: Mapped[str] = mapped_column(Text, primary_key=True)
    participant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)


def _metric_position(code: str) -> MappedColumn[int]:
    column = f"{code}_position"
    return mapped_column(
        Integer,
        CheckConstraint(
            f"{column} BETWEEN 1 AND 20", name=f"ck_act_one_states_{column}"
        ),
        server_default=text("1"),
    )


class ActOneState(Base):
    __tablename__ = "act_one_states"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(finance_snapshot) = 'object'",
            name="ck_act_one_states_finance_snapshot_object",
        ),
        CheckConstraint(
            "jsonb_typeof(development_work) = 'object'",
            name="ck_act_one_states_development_work_object",
        ),
        CheckConstraint(
            "act_number BETWEEN 1 AND 7", name="ck_act_one_states_act_number"
        ),
        CheckConstraint("version >= 1", name="ck_act_one_states_version"),
        CheckConstraint("clients >= 0", name="ck_act_one_states_clients"),
        CheckConstraint("action_points >= 0", name="ck_act_one_states_action_points"),
        CheckConstraint(
            "experiments_per_development_team > 0",
            name="ck_act_one_states_experiments",
        ),
        CheckConstraint(
            "starting_roll BETWEEN 1 AND 10", name="ck_act_one_states_starting_roll"
        ),
        CheckConstraint(
            "hiring_level BETWEEN 0 AND 9", name="ck_act_one_states_hiring_level"
        ),
        CheckConstraint(
            "hiring_capacity = (ARRAY[2,3,4,5,5,6,6,7,7,8])[hiring_level + 1]",
            name="ck_act_one_states_hiring_capacity",
        ),
        CheckConstraint(
            "reputation_level BETWEEN 0 AND 9",
            name="ck_act_one_states_reputation_level",
        ),
        CheckConstraint(
            "process_level BETWEEN 0 AND 6", name="ck_act_one_states_process_level"
        ),
        CheckConstraint(
            "advertising_level BETWEEN 0 AND 8",
            name="ck_act_one_states_advertising_level",
        ),
        CheckConstraint(
            "infrastructure_level BETWEEN 0 AND 3",
            name="ck_act_one_states_infrastructure_level",
        ),
        CheckConstraint(
            "jsonb_typeof(hired_development_team_grades) = 'array'",
            name="ck_act_one_states_team_grades_array",
        ),
        CheckConstraint(
            "CASE WHEN development_team_ids IS NULL THEN TRUE "
            "WHEN jsonb_typeof(development_team_ids) = 'array' AND "
            "jsonb_typeof(hired_development_team_grades) = 'array' THEN "
            "jsonb_array_length(development_team_ids) = "
            "jsonb_array_length(hired_development_team_grades) ELSE FALSE END",
            name="ck_act_one_states_team_ids_array",
        ),
        CheckConstraint(
            "jsonb_typeof(marketing_roster) = 'object'",
            name="ck_act_one_states_marketing_roster_object",
        ),
    )

    session_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("game_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    act_number: Mapped[int] = mapped_column(
        Integer, primary_key=True, server_default=text("1")
    )
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finance_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    result: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    marketing_decision: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    development_work: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    balance: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    clients: Mapped[int] = mapped_column(Integer, nullable=False)
    action_points: Mapped[int] = mapped_column(Integer, nullable=False)
    hiring_level: Mapped[int] = mapped_column(Integer, nullable=False)
    hiring_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    reputation_level: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    process_level: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    advertising_level: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    infrastructure_level: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    hired_development_team_grades: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False
    )
    development_team_ids: Mapped[list[str] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    marketing_roster: Mapped[dict[str, str] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    experiments_per_development_team: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    starting_roll: Mapped[int] = mapped_column(Integer, nullable=False)
    starting_bonus_available: Mapped[bool] = mapped_column(Boolean, nullable=False)
    orders_per_client_position: Mapped[int] = _metric_position("orders_per_client")
    average_price_position: Mapped[int] = _metric_position("average_price")
    payment_conversion_position: Mapped[int] = _metric_position("payment_conversion")
    retention_position: Mapped[int] = _metric_position("retention")
    virality_position: Mapped[int] = _metric_position("virality")


class GameCommand(Base):
    __tablename__ = "game_commands"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            name="fk_game_commands_participant",
            ondelete="CASCADE",
        ),
    )

    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    participant_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    command_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    request: Mapped[dict] = mapped_column(JSONB(none_as_null=True))
    response: Mapped[dict] = mapped_column(JSONB(none_as_null=True))


class Loan(Base):
    __tablename__ = "loans"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "issued_act"],
            ["act_one_states.session_id", "act_one_states.act_number"],
            name="fk_loans_issued_act",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["session_id", "repaid_act"],
            ["act_one_states.session_id", "act_one_states.act_number"],
            name="fk_loans_repaid_act",
        ),
        CheckConstraint("principal = 250", name="ck_loans_principal"),
        CheckConstraint("due_act >= issued_act", name="ck_loans_due_act"),
        CheckConstraint(
            "overdue_since_act >= due_act", name="ck_loans_overdue_since_act"
        ),
        CheckConstraint(
            "(repaid_act IS NULL AND repaid_at IS NULL AND repayment_amount IS NULL) "
            "OR (repaid_act IS NOT NULL AND repaid_at IS NOT NULL "
            "AND repayment_amount IS NOT NULL AND repaid_act >= issued_act "
            "AND repayment_amount IN (250, 300))",
            name="ck_loans_repayment",
        ),
    )

    loan_id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    session_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    issued_act: Mapped[int] = mapped_column(Integer)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
    principal: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    due_act: Mapped[int] = mapped_column(Integer)
    overdue_since_act: Mapped[int | None] = mapped_column(Integer)
    repaid_act: Mapped[int | None] = mapped_column(Integer)
    repaid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    repayment_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
