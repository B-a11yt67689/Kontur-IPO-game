"""Transactional first-act operations and construction of public snapshots."""

import hashlib
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import DecimalException
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.act_one_baseline import build_act_one_baseline
from app.act_one_schemas import (
    ActOneSnapshot,
    MarketingPreviewInputs,
    MarketingPreviewResult,
    MetricSnapshot,
    PnlPreviewInputs,
    PnlPreviewResult,
    ProductMetricsSnapshot,
    StartingBonusSnapshot,
)
from app.auth import unauthorized
from app.database import create_database_engine, transaction
from app.development_payroll import calculate_development_payroll
from app.marketing_forecast import calculate_marketing_forecast
from app.marketing_scenario import AdvertisingCampaign, MarketingScenario
from app.metric_tracks import get_metric_value
from app.models import ActOneState, GameSession, Participant, RoleAssignment
from app.pnl import PnlInputs, calculate_act_pnl
from app.schemas import RoleCode
from app.starting_bonus import resolve_starting_roll
from app.strategy_tracks import FIRST_HIRING_UPGRADE_COST as FIRST_HIRING_UPGRADE_COST
from app.strategy_tracks import upgrade_hiring_track
from app.support_payroll import calculate_support_payroll


@contextmanager
def act_one_transaction() -> Iterator[Session]:
    """Own the engine and translate database failures, including failed commit."""
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                yield session
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(status_code=503, detail="Act one unavailable") from None


def locked_game(session: Session, session_id: UUID) -> GameSession:
    """Serialize changes to a session with preparation and other act actions."""
    game = session.scalar(
        select(GameSession).where(GameSession.id == session_id).with_for_update()
    )
    if game is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return game


def participant_digest(credential: str) -> str:
    return hashlib.sha256(credential.encode("utf-8")).hexdigest()


def require_session_role(
    session: Session, session_id: UUID, credential: str, role: RoleCode
) -> UUID:
    """Check membership and role without loading phase or mutable act state."""
    actor = session.execute(
        _participant_role_query(credential).where(Participant.session_id == session_id)
    ).one_or_none()
    if actor is None:
        raise unauthorized()
    _require_role(actor.role_code, role)
    return actor.id


def _require_role(actual_role: str | None, required_role: RoleCode) -> None:
    if actual_role != required_role:
        raise HTTPException(status_code=403, detail="Required role is not assigned")


def _participant_role_query(credential: str) -> Select:
    return (
        select(Participant.id, RoleAssignment.role_code)
        .select_from(Participant)
        .outerjoin(
            RoleAssignment,
            and_(
                RoleAssignment.session_id == Participant.session_id,
                RoleAssignment.participant_id == Participant.id,
            ),
        )
        .where(
            Participant.credential_digest == participant_digest(credential),
        )
    )


def _metric_snapshot(code: str, position: int) -> MetricSnapshot:
    return MetricSnapshot(position=position, value=get_metric_value(code, position))


def build_act_one_snapshot(state: ActOneState) -> ActOneSnapshot:
    bonus = resolve_starting_roll(state.starting_roll)
    return ActOneSnapshot(
        session_id=state.session_id,
        act_number=state.act_number,
        started_at=state.started_at,
        balance=state.balance,
        clients=state.clients,
        action_points=state.action_points,
        hiring_level=state.hiring_level,
        hiring_capacity=state.hiring_capacity,
        hired_development_team_grades=list(state.hired_development_team_grades),
        experiments_per_development_team=state.experiments_per_development_team,
        metrics=ProductMetricsSnapshot(
            orders_per_client=_metric_snapshot(
                "orders_per_client", state.orders_per_client_position
            ),
            average_price=_metric_snapshot(
                "average_price", state.average_price_position
            ),
            payment_conversion=_metric_snapshot(
                "payment_conversion", state.payment_conversion_position
            ),
            retention=_metric_snapshot("retention", state.retention_position),
            virality=_metric_snapshot("virality", state.virality_position),
        ),
        starting_bonus=StartingBonusSnapshot(
            roll=bonus.roll,
            code=bonus.code,
            description=bonus.description,
            available=state.starting_bonus_available,
        ),
    )


def start_act_one(session_id: UUID) -> ActOneSnapshot:
    """Create the act once or return its current committed state on a retry."""
    with act_one_transaction() as session:
        game = locked_game(session, session_id)
        state = session.get(ActOneState, (session_id, 1))
        if game.status in ("act_one", "act_one_finance", "act_one_completed"):
            if state is None:
                raise HTTPException(status_code=409, detail="Act one state missing")
        elif game.status == "preparation":
            roles = set(
                session.scalars(
                    select(RoleAssignment.role_code).where(
                        RoleAssignment.session_id == session_id
                    )
                )
            )
            if (
                game.captain_participant_id is None
                or roles != {"cto", "cmo", "people", "cfo"}
                or state is not None
            ):
                raise HTTPException(status_code=409, detail="Session is not ready")
            baseline = build_act_one_baseline()
            bonus = resolve_starting_roll(secrets.randbelow(10) + 1)
            state = ActOneState(
                session_id=session_id,
                act_number=1,
                balance=baseline.balance,
                clients=baseline.clients + bonus.client_bonus,
                action_points=baseline.available_action_points
                + bonus.action_point_bonus,
                hiring_level=baseline.hiring_level,
                hiring_capacity=baseline.hiring_capacity,
                hired_development_team_grades=list(
                    baseline.hired_development_team_grades
                ),
                experiments_per_development_team=baseline.experiments_per_development_team,
                starting_roll=bonus.roll,
                starting_bonus_available=bonus.deferred,
            )
            session.add(state)
            game.status = "act_one"
            session.flush()
        else:
            raise HTTPException(status_code=409, detail="Session cannot start act one")
        response = build_act_one_snapshot(state)
    return response


def read_act_one(
    session_id: UUID,
    credential: str,
    *,
    required_role: RoleCode | None = None,
    allow_completed: bool = False,
) -> ActOneSnapshot:
    """Authorize membership and read the act from one PostgreSQL snapshot."""
    actor = (
        _participant_role_query(credential)
        .where(Participant.session_id == GameSession.id)
        .correlate(GameSession)
    )
    statement = (
        select(
            GameSession.status,
            ActOneState,
            actor.with_only_columns(RoleAssignment.role_code).scalar_subquery(),
        )
        .outerjoin(
            ActOneState,
            and_(ActOneState.session_id == GameSession.id, ActOneState.act_number == 1),
        )
        .where(GameSession.id == session_id, actor.exists())
    )
    with act_one_transaction() as session:
        row = session.execute(statement).one_or_none()
        if row is None:
            raise unauthorized()
        status, state, role_code = row
        if required_role is not None:
            _require_role(role_code, required_role)
        readable_phases = (
            ("act_one", "act_one_finance", "act_one_completed")
            if allow_completed
            else ("act_one",)
        )
        if status not in readable_phases or state is None:
            raise HTTPException(status_code=409, detail="Act one is not available")
        response = build_act_one_snapshot(state)
    return response


def preview_act_one_pnl(
    session_id: UUID, credential: str, inputs: PnlPreviewInputs
) -> PnlPreviewResult:
    """Calculate P&L without writing results or ending the current act."""
    snapshot = read_act_one(session_id, credential, required_role="cfo")
    scenario = inputs.model_dump(exclude_unset=True)
    scenario.setdefault("average_price", snapshot.metrics.average_price.value)
    scenario.setdefault("orders_per_client", snapshot.metrics.orders_per_client.value)
    try:
        if "development_payroll" not in scenario:
            scenario["development_payroll"] = calculate_development_payroll(
                snapshot.hired_development_team_grades
            )
        if "support_payroll" not in scenario:
            scenario["support_payroll"] = calculate_support_payroll(
                inputs.clients
            ).payroll
        result = calculate_act_pnl(
            PnlInputs(
                act_number=1,
                balance_at_start=snapshot.balance,
                **scenario,
            )
        )
    except DecimalException:
        raise HTTPException(
            status_code=422, detail="P&L inputs cannot be represented"
        ) from None
    return PnlPreviewResult.model_validate(result)


def preview_act_one_marketing(
    session_id: UUID, credential: str, inputs: MarketingPreviewInputs
) -> MarketingPreviewResult:
    """Forecast hypothetical marketing using the CFO's current act snapshot."""
    snapshot = read_act_one(session_id, credential, required_role="cfo")
    advertising = (
        AdvertisingCampaign(**inputs.advertising.model_dump())
        if inputs.advertising is not None
        else None
    )
    scenario = MarketingScenario(inputs.seo_team_grades, advertising)
    try:
        result = calculate_marketing_forecast(snapshot, scenario)
    except DecimalException:
        raise HTTPException(
            status_code=422, detail="Marketing inputs cannot be represented"
        ) from None
    return MarketingPreviewResult.model_validate(result)


def apply_hiring_upgrade(state: ActOneState, *, first_only: bool = False) -> bool:
    """Buy the next capacity step, preserving the first-step endpoint's replay."""
    if first_only and state.hiring_level != 0:
        return False
    return upgrade_hiring_track(state)


def upgrade_hiring(session_id: UUID, credential: str) -> ActOneSnapshot:
    """Buy capacity 2 -> 3 once; actual teams and other resources stay intact."""
    with act_one_transaction() as session:
        require_session_role(session, session_id, credential, "people")
        game = locked_game(session, session_id)
        if game.status != "act_one":
            raise HTTPException(status_code=409, detail="Act one is not available")
        # Load state only after waiting for the shared game lock, so a queued
        # request observes committed resources rather than a stale ORM object.
        state = session.get(ActOneState, (session_id, 1))
        if state is None:
            raise HTTPException(status_code=409, detail="Act one state missing")
        if apply_hiring_upgrade(state, first_only=True):
            state.version += 1
            session.flush()
        response = build_act_one_snapshot(state)
    return response


def apply_starting_metric(state: ActOneState) -> bool:
    """Apply the saved roll's bonus to the locked act state once."""
    bonus = resolve_starting_roll(state.starting_roll)
    if not 2 <= bonus.roll <= 6:
        raise HTTPException(status_code=409, detail="No starting metric bonus")
    if not state.starting_bonus_available:
        return False
    position_field = f"{bonus.code}_position"
    position = getattr(state, position_field)
    if position == 20:
        raise HTTPException(status_code=409, detail="Metric at maximum position")
    setattr(state, position_field, position + 1)
    state.starting_bonus_available = False
    return True


def apply_metric_bonus(session_id: UUID, credential: str) -> ActOneSnapshot:
    """Advance the saved roll's metric once at the captain's request."""
    with act_one_transaction() as session:
        actor_id = session.scalar(
            select(Participant.id).where(
                Participant.session_id == session_id,
                Participant.credential_digest == participant_digest(credential),
            )
        )
        if actor_id is None:
            raise unauthorized()
        game = locked_game(session, session_id)
        if game.captain_participant_id != actor_id:
            raise HTTPException(status_code=403, detail="Captain required")
        if game.status != "act_one":
            raise HTTPException(status_code=409, detail="Act one is not available")
        state = session.get(ActOneState, (session_id, 1))
        if state is None:
            raise HTTPException(status_code=409, detail="Act one state missing")

        if apply_starting_metric(state):
            state.version += 1
            session.flush()
        response = build_act_one_snapshot(state)
    return response
