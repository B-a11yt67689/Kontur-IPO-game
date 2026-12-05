"""Versioned decisions and result persistence for the first act."""

import secrets
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from pydantic import TypeAdapter
from sqlalchemy import Select, and_, select
from sqlalchemy.orm import Session

from app.act_finances import FinanceSnapshot, calculate_actual_finances
from app.act_marketing_roster import (
    MARKETING_HIRE_COSTS,
    change_marketing_team,
    confirmed_marketing_scenario,
    marketing_roster,
)
from app.act_one import (
    act_one_transaction,
    apply_hiring_upgrade,
    apply_starting_metric,
    build_act_one_snapshot,
    locked_game,
    participant_digest,
)
from app.act_one_command_schemas import (
    ActOneCommand,
    ActOneCommandResponse,
    ConfirmMarketingCommand,
    FinancialActOneResult,
    SavedActOneResult,
)
from app.act_one_conflict import ActOneConflict
from app.auth import unauthorized
from app.development_assignments import (
    assign_development,
    check_development_replacement,
    check_infrastructure_upgrade,
    detach_development_team,
)
from app.development_roster import change_development_team
from app.development_work import read_work
from app.loan_ledger import issue_loan, read_loan_operations
from app.loan_repayment import mark_overdue_at_close, repay_loan
from app.models import (
    ActOneState,
    GameCommand,
    GameSession,
    Participant,
    RoleAssignment,
)
from app.product_experiments import run_experiment
from app.strategy_tracks import advertising_limit, upgrade_track
from app.technical_debt import apply_infrastructure_bonus, read_debt_assessment
from app.valuation import calculate_valuation

_SAVED_RESULT = TypeAdapter(SavedActOneResult)

_REQUIRED_ROLE = {
    "upgrade_hiring": "people",
    "confirm_marketing": "cmo",
    "prepare_finances": "cfo",
    "take_loan": "cfo",
    "repay_loan": "cfo",
    "close_act": "cfo",
    "hire_development": "people",
    "replace_development": "people",
    "dismiss_development": "people",
    "set_marketing_team": "cmo",
    "assign_development": "cto",
    "run_experiment": "cto",
}
_TRACK_ROLE = {
    "reputation": "people",
    "process": "cto",
    "advertising": "cmo",
    "infrastructure": "cto",
}


def _participant_query(session_id: UUID, credential: str) -> Select[tuple[UUID]]:
    return select(Participant.id).where(
        Participant.session_id == session_id,
        Participant.credential_digest == participant_digest(credential),
    )


def _require_actor(
    session: Session, game: GameSession, actor_id: UUID, command: ActOneCommand
) -> None:
    if command.action in (
        "apply_metric_bonus",
        "use_experiment_bonus",
        "use_infrastructure_bonus",
    ):
        if game.captain_participant_id != actor_id:
            raise HTTPException(status_code=403, detail="Captain required")
        return
    role = session.scalar(
        select(RoleAssignment.role_code).where(
            RoleAssignment.session_id == game.id,
            RoleAssignment.participant_id == actor_id,
        )
    )
    required = (
        _TRACK_ROLE[command.track]
        if command.action == "upgrade_strategy"
        else _REQUIRED_ROLE[command.action]
    )
    if role != required:
        raise HTTPException(status_code=403, detail="Required role is not assigned")


def _confirm_marketing(state: ActOneState, command: ConfirmMarketingCommand) -> None:
    if state.marketing_decision is not None:
        raise ActOneConflict(
            "marketing_already_confirmed", "Marketing already confirmed"
        )
    hire_advertising = command.advertising_clients is not None
    if hire_advertising and command.advertising_clients > advertising_limit(
        state.advertising_level
    ):
        raise ActOneConflict(
            "advertising_limit", "Advertising traffic exceeds the strategy limit"
        )
    if state.marketing_roster is None and command.hire_seo is not None:
        # Existing clients can still combine Junior hiring and confirmation.
        roster = {}
        if command.hire_seo:
            roster["seo"] = "junior"
        if hire_advertising:
            roster["advertising"] = "junior"
        cost = sum(
            MARKETING_HIRE_COSTS[direction][grade]
            for direction, grade in roster.items()
        )
    else:
        roster = marketing_roster(state)
        cost = 0
        if command.hire_seo is not None and command.hire_seo != ("seo" in roster):
            raise ActOneConflict(
                "marketing_roster_mismatch", "SEO choice must match the hired roster"
            )
        if hire_advertising != ("advertising" in roster):
            raise ActOneConflict(
                "marketing_roster_mismatch",
                "Choose a volume for the hired advertising team",
            )
    if state.action_points < cost:
        raise ActOneConflict("insufficient_action_points", "Not enough action points")
    state.action_points -= cost
    state.marketing_roster = roster
    state.marketing_decision = {
        "hire_seo": "seo" in roster,
        "advertising_clients": command.advertising_clients,
        "advertising_roll": secrets.randbelow(20) + 1 if hire_advertising else None,
        "action_points_spent": cost,
    }


def _actual_finances(state: ActOneState) -> FinanceSnapshot:
    scenario = confirmed_marketing_scenario(state)
    if scenario is None:
        raise ActOneConflict("marketing_pending", "Marketing must be confirmed first")
    return calculate_actual_finances(
        build_act_one_snapshot(state), scenario, state.version + 1
    )


def _close_act(session: Session, game: GameSession, state: ActOneState) -> None:
    finances = FinanceSnapshot.model_validate(state.finance_snapshot)
    pnl = finances.pnl
    mark_overdue_at_close(session, state)
    operations = read_loan_operations(session, state)
    balance = operations.balance_after_financing(finances.balance_after_operations)
    work = read_work(state)
    work["assessment"] = read_debt_assessment(session, state)
    state.development_work = work
    completed_at = datetime.now(UTC)
    result = FinancialActOneResult(
        session_id=state.session_id,
        act_number=state.act_number,
        status="bankrupt" if balance < 0 else "completed",
        completed_at=completed_at,
        clients_at_end=pnl.clients_at_end,
        gross_revenue=format(pnl.gross_revenue, "f"),
        advertising_budget=format(pnl.advertising_budget, "f"),
        total_cogs=format(pnl.total_cogs, "f"),
        operating_costs=format(pnl.operating_costs, "f"),
        operating_result=format(pnl.operating_result, "f"),
        balance_at_start=format(pnl.balance_at_start, "f"),
        balance_at_end=format(balance, "f"),
        pnl=pnl,
        balance_after_operations=format(finances.balance_after_operations, "f"),
        loan_proceeds=format(operations.loan_proceeds, "f"),
        loan_repayments=format(operations.loan_repayments, "f"),
        loans=operations.loans,
        valuation=calculate_valuation(
            state.act_number, state.reputation_level, pnl.clients_at_end, balance
        ),
    )
    state.completed_at = completed_at
    state.result = result.model_dump(mode="json")
    game.status = f"act_one_{result.status}"


def _apply_command(
    session: Session, game: GameSession, state: ActOneState, command: ActOneCommand
) -> bool:
    if command.action == "upgrade_hiring":
        return apply_hiring_upgrade(state)
    if command.action == "apply_metric_bonus":
        return apply_starting_metric(state)
    if command.action == "upgrade_strategy":
        if command.track == "advertising" and state.marketing_decision is not None:
            raise ActOneConflict(
                "marketing_already_confirmed", "Marketing already confirmed"
            )
        if command.track == "infrastructure":
            check_infrastructure_upgrade(state, state.infrastructure_level + 1)
        return upgrade_track(state, command.track)
    if command.action == "hire_development":
        return change_development_team(state, "hire", command.grade, None)
    if command.action == "replace_development":
        check_development_replacement(state, command.team_id, command.grade)
        return change_development_team(state, "replace", command.grade, command.team_id)
    if command.action == "dismiss_development":
        detach_development_team(state, command.team_id)
        return change_development_team(state, "dismiss", None, command.team_id)
    if command.action == "set_marketing_team":
        return change_marketing_team(state, command.direction, command.grade)
    if command.action == "assign_development":
        return assign_development(state, command.team_id, command.target)
    if command.action == "run_experiment":
        return run_experiment(state, command.team_id)
    if command.action == "use_experiment_bonus":
        return run_experiment(state, command.team_id, bonus=True)
    if command.action == "use_infrastructure_bonus":
        return apply_infrastructure_bonus(state)
    if command.action == "confirm_marketing":
        _confirm_marketing(state, command)
    elif command.action == "take_loan":
        if not issue_loan(session, state, due_act=state.act_number + 1):
            raise ActOneConflict(
                "loan_limit_reached", "Two loans already issued this act"
            )
    elif command.action == "repay_loan":
        repay_loan(
            session,
            state,
            command.loan_id,
            use_interest_free_bonus=command.use_interest_free_bonus,
        )
    elif command.action == "prepare_finances":
        state.finance_snapshot = _actual_finances(state).model_dump(mode="json")
        game.status = "act_one_finance"
    else:
        _close_act(session, game, state)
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

        _require_actor(session, game, actor_id, command)
        state = session.get(ActOneState, (session_id, 1))
        if state is not None and state.version != command.expected_version:
            raise ActOneConflict(
                "stale_version",
                "Expected version does not match the current act version",
                current_version=state.version,
            )
        if command.action == "close_act" and game.status == "act_one":
            raise ActOneConflict(
                "finance_phase_required", "Use prepare_finances before close_act"
            )
        if (
            command.action in ("take_loan", "repay_loan")
            and game.status != "act_one_finance"
        ):
            raise ActOneConflict("finance_phase_required", "Financial phase required")
        if state is None or (
            game.status != "act_one"
            and not (
                game.status == "act_one_finance"
                and command.action in ("close_act", "take_loan", "repay_loan")
            )
        ):
            raise ActOneConflict("act_not_active", "Act one is not active")

        try:
            applied = _apply_command(session, game, state, command)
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


def read_act_one_result(session_id: UUID, credential: str) -> SavedActOneResult:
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
        return _SAVED_RESULT.validate_python(row.result)
