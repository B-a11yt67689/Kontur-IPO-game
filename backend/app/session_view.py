"""Participant-scoped state used to restore the current game screen."""

from typing import Literal, cast
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, JsonValue
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.act_marketing_roster import (
    MARKETING_HIRE_COSTS,
    confirmed_marketing_scenario,
    marketing_roster,
)
from app.act_one import (
    build_act_one_snapshot,
    participant_digest,
)
from app.act_one_command_schemas import ActOneCommandPhase, SavedActOneResult
from app.act_one_schemas import ActOneSnapshot, MarketingResultSchema
from app.auth import unauthorized
from app.database import create_database_engine, transaction
from app.development_assignments import (
    check_infrastructure_upgrade,
    infrastructure_assignment_cost,
)
from app.development_roster import development_teams
from app.development_work import read_work
from app.loan_ledger import FinanceView, build_finance_view
from app.loan_repayment import can_repay_loan
from app.marketing_scenario import calculate_marketing_scenario
from app.models import ActOneState, GameSession, Participant, RoleAssignment
from app.schemas import LobbyParticipant, PreparationRoles, RoleCode
from app.strategy_tracks import experiment_limits, track_snapshot
from app.technical_debt import read_debt_assessment

SessionPhase = Literal["lobby", "preparation"] | ActOneCommandPhase
SessionAction = Literal[
    "select_role",
    "upgrade_hiring",
    "apply_metric_bonus",
    "confirm_marketing",
    "prepare_finances",
    "take_loan",
    "repay_loan",
    "preview_marketing",
    "close_act",
    "view_result",
    "upgrade_reputation",
    "upgrade_process",
    "upgrade_advertising",
    "upgrade_infrastructure",
    "hire_development",
    "replace_development",
    "dismiss_development",
    "set_marketing_team",
    "assign_development",
    "run_experiment",
    "use_experiment_bonus",
    "use_infrastructure_bonus",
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
    finance: FinanceView | None
    result: SavedActOneResult | None
    available_actions: list[SessionAction]
    strategies: dict[str, JsonValue] | None
    development_teams: list[dict[str, str]]
    marketing_roster: dict[str, str]
    marketing_hire_costs: dict[str, dict[str, int]]
    marketing_actual: MarketingResultSchema | None
    development_work: dict[str, JsonValue] | None
    technical_debt: dict[str, JsonValue] | None
    infrastructure_assignment_costs: dict[str, int | None] | None


def _available_actions(
    phase: SessionPhase,
    role: RoleCode | None,
    is_captain: bool,
    roles: PreparationRoles,
    state: ActOneState | None,
    snapshot: ActOneSnapshot | None,
    strategies: dict | None,
    finance: FinanceView | None,
) -> list[SessionAction]:
    if phase == "preparation":
        if role is None and None in (roles.cto, roles.cmo, roles.people, roles.cfo):
            return ["select_role"]
        return []
    if phase == "act_one_finance":
        if role != "cfo" or finance is None:
            return []
        finance_actions: list[SessionAction] = []
        if finance.remaining_issues:
            finance_actions.append("take_loan")
        if can_repay_loan(finance):
            finance_actions.append("repay_loan")
        return [*finance_actions, "close_act"]
    if phase in ("act_one_completed", "act_one_bankrupt"):
        return ["view_result"]
    if phase != "act_one" or state is None or snapshot is None or strategies is None:
        return []

    actions: list[SessionAction] = []
    work = read_work(state)
    teams = development_teams(state)
    used_teams = {experiment["team_id"] for experiment in work["experiments"]}
    has_unlocked_team = any(team["team_id"] not in used_teams for team in teams)
    eligible = []
    quotas = experiment_limits(state.process_level)
    for team in teams:
        team_id = team["team_id"]
        target = work["assignments"].get(team_id)
        if target is None or target == "infrastructure":
            continue
        if getattr(snapshot.metrics, target).position < 20:
            used = sum(
                row["team_id"] == team_id and not row["bonus"]
                for row in work["experiments"]
            )
            eligible.append(used < quotas[team["grade"]])

    def can_upgrade(track: str) -> bool:
        next_step = strategies[track]["next"]
        return next_step is not None and next_step["available"]

    if role == "people":
        if can_upgrade("hiring"):
            actions.append("upgrade_hiring")
        if can_upgrade("reputation"):
            actions.append("upgrade_reputation")
        if len(state.hired_development_team_grades) < state.hiring_capacity:
            actions.append("hire_development")
        if has_unlocked_team:
            actions.extend(("replace_development", "dismiss_development"))
    if role == "cto":
        if can_upgrade("process"):
            actions.append("upgrade_process")
        if can_upgrade("infrastructure"):
            actions.append("upgrade_infrastructure")
        if has_unlocked_team:
            actions.append("assign_development")
        if any(eligible):
            actions.append("run_experiment")

    bonus = snapshot.starting_bonus
    if (
        is_captain
        and bonus.available
        and 2 <= bonus.roll <= 6
        and getattr(snapshot.metrics, bonus.code).position < 20
    ):
        actions.append("apply_metric_bonus")
    if is_captain and bonus.available and bonus.roll == 7 and eligible:
        actions.append("use_experiment_bonus")
    if is_captain and bonus.available and bonus.roll == 8:
        actions.append("use_infrastructure_bonus")

    if role == "cmo" and state.marketing_decision is None:
        actions.extend(("confirm_marketing", "set_marketing_team"))
        if can_upgrade("advertising"):
            actions.append("upgrade_advertising")
    if role == "cfo":
        actions.append("preview_marketing")
        if state.marketing_decision is not None:
            actions.append("prepare_finances")
    return actions


def read_session_state(session_id: UUID, credential: str) -> SessionStateView:
    """Read authorization, roster, phase and act in one PostgreSQL snapshot."""
    try:
        engine = create_database_engine()
        try:
            # The act version and its loan rows must share one MVCC snapshot.
            reader = engine.execution_options(isolation_level="REPEATABLE READ")
            with transaction(reader) as session:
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
    strategies = track_snapshot(state) if state is not None else None
    work = read_work(state) if state is not None else None
    assessment = None
    actual = None
    assignment_costs = None
    if state is not None:
        next_infrastructure = strategies["infrastructure"]["next"]
        if next_infrastructure is not None and next_infrastructure["available"]:
            try:
                check_infrastructure_upgrade(state, next_infrastructure["level"])
            except HTTPException:
                next_infrastructure["available"] = False
                next_infrastructure["blocked_by_assignments"] = True
        assessment = read_debt_assessment(session, state)
        scenario = confirmed_marketing_scenario(state)
        if scenario is not None:
            actual = MarketingResultSchema.model_validate(
                calculate_marketing_scenario(state.act_number, scenario)
            )
        assignment_costs = {
            grade: infrastructure_assignment_cost(state, grade)
            for grade in ("junior", "middle", "senior")
        }

    finance = (
        build_finance_view(session, state, is_cfo=role == "cfo") if state else None
    )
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
        finance=finance,
        result=state.result if state is not None else None,
        available_actions=_available_actions(
            phase, role, is_captain, roles, state, snapshot, strategies, finance
        ),
        strategies=strategies,
        development_teams=development_teams(state) if state is not None else [],
        marketing_roster=marketing_roster(state) if state is not None else {},
        marketing_hire_costs=MARKETING_HIRE_COSTS,
        marketing_actual=actual,
        development_work=work,
        technical_debt=assessment,
        infrastructure_assignment_costs=assignment_costs,
    )
