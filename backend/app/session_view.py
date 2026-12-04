"""Participant-scoped state used to restore the current game screen."""

from typing import Literal, cast
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, JsonValue
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.act_one import (
    FIRST_HIRING_UPGRADE_COST,
    build_act_one_snapshot,
    participant_digest,
)
from app.act_one_command_schemas import ActOneResult
from app.act_one_schemas import ActOneSnapshot
from app.auth import unauthorized
from app.database import create_database_engine, transaction
from app.models import ActOneState, GameSession, Participant, RoleAssignment
from app.schemas import LobbyParticipant, PreparationRoles, RoleCode

SessionPhase = Literal["lobby", "preparation", "act_one", "act_one_completed"]
SessionAction = Literal[
    "select_role",
    "upgrade_hiring",
    "apply_metric_bonus",
    "confirm_marketing",
    "preview_marketing",
    "close_act",
    "view_result",
]


class SessionStateView(BaseModel):
    session_id: UUID
    name: str
    phase: SessionPhase = Field(description="Current screen phase for this session.")
    version: int = Field(ge=0, description="Act version, or 0 before it starts.")
    participant_id: UUID
    role: RoleCode | None
    is_captain: bool
    participants: list[LobbyParticipant]
    captain_participant_id: UUID | None
    roles: PreparationRoles
    act: ActOneSnapshot | None = Field(
        description="First-act snapshot in the existing act resource format."
    )
    marketing_decision: dict[str, JsonValue] | None
    result: ActOneResult | None
    available_actions: list[SessionAction]


def _available_actions(
    phase: SessionPhase,
    role: RoleCode | None,
    is_captain: bool,
    roles: PreparationRoles,
    state: ActOneState | None,
    snapshot: ActOneSnapshot | None,
) -> list[SessionAction]:
    if phase == "preparation":
        if role is None and None in (roles.cto, roles.cmo, roles.people, roles.cfo):
            return ["select_role"]
        return []
    if phase == "act_one_completed":
        return ["view_result"]
    if phase != "act_one" or state is None or snapshot is None:
        return []

    actions: list[SessionAction] = []
    if (
        role == "people"
        and state.hiring_level == 0
        and state.action_points >= FIRST_HIRING_UPGRADE_COST
    ):
        actions.append("upgrade_hiring")

    bonus = snapshot.starting_bonus
    if (
        is_captain
        and bonus.available
        and 2 <= bonus.roll <= 6
        and getattr(snapshot.metrics, bonus.code).position < 20
    ):
        actions.append("apply_metric_bonus")

    if role == "cmo" and state.marketing_decision is None:
        actions.append("confirm_marketing")
    if role == "cfo":
        actions.append("preview_marketing")
        if state.marketing_decision is not None:
            actions.append("close_act")
    return actions


def read_session_state(session_id: UUID, credential: str) -> SessionStateView:
    """Read authorization, roster, phase and act in one PostgreSQL snapshot."""
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                return _read_session_state(session, session_id, credential)
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Session state lookup unavailable"
        ) from None


def _read_session_state(
    session: Session, session_id: UUID, credential: str
) -> SessionStateView:
    actor = aliased(Participant)
    statement = (
        select(
            GameSession.status,
            GameSession.name,
            GameSession.captain_participant_id,
            actor.id.label("actor_id"),
            Participant.id.label("participant_id"),
            Participant.display_name,
            RoleAssignment.role_code,
            ActOneState,
        )
        .select_from(GameSession)
        .join(
            actor,
            and_(
                actor.session_id == GameSession.id,
                actor.credential_digest == participant_digest(credential),
            ),
        )
        .join(Participant, Participant.session_id == GameSession.id)
        .outerjoin(
            RoleAssignment,
            and_(
                RoleAssignment.session_id == GameSession.id,
                RoleAssignment.participant_id == Participant.id,
            ),
        )
        .outerjoin(
            ActOneState,
            and_(
                ActOneState.session_id == GameSession.id,
                ActOneState.act_number == 1,
            ),
        )
        .where(GameSession.id == session_id)
        .order_by(Participant.created_at, Participant.id)
    )
    rows = session.execute(statement).all()
    if not rows:
        raise unauthorized()

    game = rows[0]
    phase = cast(SessionPhase, game.status)
    participant_id = game.actor_id
    is_captain = game.captain_participant_id == participant_id
    role = cast(
        RoleCode | None,
        next(row.role_code for row in rows if row.participant_id == participant_id),
    )
    role_owners = {
        row.role_code: row.participant_id for row in rows if row.role_code is not None
    }
    roles = PreparationRoles(
        cto=role_owners.get("cto"),
        cmo=role_owners.get("cmo"),
        people=role_owners.get("people"),
        cfo=role_owners.get("cfo"),
    )
    state = game.ActOneState
    snapshot = build_act_one_snapshot(state) if state is not None else None

    return SessionStateView(
        session_id=session_id,
        name=game.name,
        phase=phase,
        version=state.version if state is not None else 0,
        participant_id=participant_id,
        role=role,
        is_captain=is_captain,
        participants=[
            LobbyParticipant(id=row.participant_id, display_name=row.display_name)
            for row in rows
        ],
        captain_participant_id=game.captain_participant_id,
        roles=roles,
        act=snapshot,
        marketing_decision=state.marketing_decision if state is not None else None,
        result=state.result if state is not None else None,
        available_actions=_available_actions(
            phase, role, is_captain, roles, state, snapshot
        ),
    )
