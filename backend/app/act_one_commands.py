"""Versioned decisions and result persistence for the first act."""

import secrets
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, and_, select
from sqlalchemy.orm import Session

from app.act_one import (
    act_one_transaction,
    apply_hiring_upgrade,
    apply_starting_metric,
    build_act_one_snapshot,
    locked_game,
    participant_digest,
)
from app.act_one_command_schemas import (
    ActOneAction,
    ActOneCommand,
    ActOneCommandResponse,
    ActOneResult,
    ConfirmMarketingCommand,
)
from app.auth import unauthorized
from app.marketing_forecast import calculate_marketing_forecast
from app.marketing_scenario import AdvertisingCampaign, MarketingScenario
from app.models import (
    ActOneState,
    GameCommand,
    GameSession,
    Participant,
    RoleAssignment,
)

SEO_HIRE_COST = 20
ADVERTISING_HIRE_COST = 40
_REQUIRED_ROLE = {
    "upgrade_hiring": "people",
    "confirm_marketing": "cmo",
    "close_act": "cfo",
}


class ActOneConflict(Exception):
    def __init__(
        self, code: str, detail: str, *, current_version: int | None = None
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.current_version = current_version


def _participant_query(session_id: UUID, credential: str) -> Select[tuple[UUID]]:
    return select(Participant.id).where(
        Participant.session_id == session_id,
        Participant.credential_digest == participant_digest(credential),
    )


def _require_actor(
    session: Session, game: GameSession, actor_id: UUID, action: ActOneAction
) -> None:
    if action == "apply_metric_bonus":
        if game.captain_participant_id != actor_id:
            raise HTTPException(status_code=403, detail="Captain required")
        return
    role = session.scalar(
        select(RoleAssignment.role_code).where(
            RoleAssignment.session_id == game.id,
            RoleAssignment.participant_id == actor_id,
        )
    )
    if role != _REQUIRED_ROLE[action]:
        raise HTTPException(status_code=403, detail="Required role is not assigned")


def _confirm_marketing(state: ActOneState, command: ConfirmMarketingCommand) -> None:
    if state.marketing_decision is not None:
        raise ActOneConflict(
            "marketing_already_confirmed", "Marketing already confirmed"
        )
    hire_advertising = command.advertising_clients is not None
    cost = command.hire_seo * SEO_HIRE_COST + hire_advertising * ADVERTISING_HIRE_COST
    if state.action_points < cost:
        raise ActOneConflict("insufficient_action_points", "Not enough action points")
    state.action_points -= cost
    state.marketing_decision = {
        "hire_seo": command.hire_seo,
        "advertising_clients": command.advertising_clients,
        "advertising_roll": secrets.randbelow(20) + 1 if hire_advertising else None,
        "action_points_spent": cost,
    }


def _close_act(game: GameSession, state: ActOneState) -> None:
    decision = state.marketing_decision
    if decision is None:
        raise ActOneConflict("marketing_pending", "Marketing must be confirmed first")
    advertising = (
        AdvertisingCampaign(
            grade="junior",
            roll=decision["advertising_roll"],
            advertising_clients=decision["advertising_clients"],
        )
        if decision["advertising_clients"] is not None
        else None
    )
    scenario = MarketingScenario(
        ("junior",) if decision["hire_seo"] else (), advertising
    )
    forecast = calculate_marketing_forecast(build_act_one_snapshot(state), scenario)
    completed_at = datetime.now(UTC)
    result = ActOneResult(
        session_id=state.session_id,
        status="completed",
        completed_at=completed_at,
        clients_at_end=forecast.paying_clients.clients_at_end,
        gross_revenue=format(forecast.pnl.gross_revenue, "f"),
        advertising_budget=format(forecast.marketing.advertising_budget, "f"),
        total_cogs=format(forecast.pnl.total_cogs, "f"),
        operating_costs=format(forecast.pnl.operating_costs, "f"),
        operating_result=format(forecast.pnl.result, "f"),
        balance_at_start=format(state.balance, "f"),
        balance_at_end=format(forecast.pnl.balance_after_result, "f"),
    )
    state.completed_at = completed_at
    state.result = result.model_dump(mode="json")
    game.status = "act_one_completed"


def _apply_command(
    game: GameSession, state: ActOneState, command: ActOneCommand
) -> bool:
    if command.action == "upgrade_hiring":
        return apply_hiring_upgrade(state)
    if command.action == "apply_metric_bonus":
        return apply_starting_metric(state)
    if command.action == "confirm_marketing":
        _confirm_marketing(state, command)
    else:
        _close_act(game, state)
    return True


def execute_act_one_command(
    session_id: UUID, credential: str, command: ActOneCommand
) -> tuple[ActOneCommandResponse, bool]:
    """Commit the decision and replay response together. Flag new mutations."""
    canonical_request = command.model_dump(mode="json")
    with act_one_transaction() as session:
        actor_id = session.scalar(_participant_query(session_id, credential))
        if actor_id is None:
            raise unauthorized()
        game = locked_game(session, session_id)

        previous = session.get(GameCommand, (session_id, actor_id, command.command_id))
        if previous is not None:
            if previous.request != canonical_request:
                raise ActOneConflict(
                    "command_id_reused", "Command ID was used with a different request"
                )
            return ActOneCommandResponse.model_validate(previous.response), False

        _require_actor(session, game, actor_id, command.action)
        state = session.get(ActOneState, (session_id, 1))
        if state is not None and state.version != command.expected_version:
            raise ActOneConflict(
                "stale_version",
                "Expected version does not match the current act version",
                current_version=state.version,
            )
        if game.status != "act_one" or state is None:
            raise ActOneConflict("act_not_active", "Act one is not active")

        try:
            applied = _apply_command(game, state, command)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            raise ActOneConflict("action_unavailable", str(error.detail)) from error
        if applied:
            state.version += 1
        response = ActOneCommandResponse(
            command_id=command.command_id,
            action=command.action,
            applied=applied,
            version=state.version,
            phase=game.status,
        )
        session.add(
            GameCommand(
                session_id=session_id,
                participant_id=actor_id,
                command_id=command.command_id,
                request=canonical_request,
                response=response.model_dump(mode="json"),
            )
        )
    return response, applied


def read_act_one_result(session_id: UUID, credential: str) -> ActOneResult:
    """Check participant membership and read this act in a single statement."""
    statement = (
        _participant_query(session_id, credential)
        .add_columns(ActOneState.result)
        .outerjoin(
            ActOneState,
            and_(
                ActOneState.session_id == Participant.session_id,
                ActOneState.act_number == 1,
            ),
        )
    )
    with act_one_transaction() as session:
        row = session.execute(statement).one_or_none()
        if row is None:
            raise unauthorized()
        if row.result is None:
            raise ActOneConflict("act_result_pending", "Act one result is pending")
        return ActOneResult.model_validate(row.result)
