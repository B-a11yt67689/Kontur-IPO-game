"""HTTP routes for the first act, independent of the application module."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.concurrency import run_in_threadpool

from app.act_one import (
    apply_metric_bonus,
    preview_act_one_marketing,
    preview_act_one_pnl,
    read_act_one,
    start_act_one,
    upgrade_hiring,
)
from app.act_one_schemas import (
    ActOneSnapshot,
    EmptyActOneCommand,
    MarketingPreviewInputs,
    MarketingPreviewResult,
    PnlPreviewInputs,
    PnlPreviewResult,
)
from app.auth import require_admin, unauthorized
from app.session_events import publish_session_change

router = APIRouter()
participant_bearer = HTTPBearer(auto_error=False)


def participant_credential(
    credentials: HTTPAuthorizationCredentials | None = Depends(participant_bearer),
) -> str:
    """Require a participant Bearer before attempting any database access."""
    if credentials is None:
        raise unauthorized()
    return credentials.credentials


@router.post(
    "/sessions/{session_id}/acts/1/start",
    response_model=ActOneSnapshot,
    dependencies=[Depends(require_admin)],
)
async def start_first_act(
    request: Request,
    session_id: UUID,
    payload: EmptyActOneCommand | None = None,
) -> ActOneSnapshot:
    response = await run_in_threadpool(start_act_one, session_id)
    await publish_session_change(request, session_id)
    return response


@router.get("/sessions/{session_id}/acts/1", response_model=ActOneSnapshot)
def get_first_act(
    session_id: UUID, credential: str = Depends(participant_credential)
) -> ActOneSnapshot:
    return read_act_one(session_id, credential, allow_completed=True)


@router.post(
    "/sessions/{session_id}/acts/1/hiring/upgrade", response_model=ActOneSnapshot
)
async def upgrade_first_hiring_level(
    request: Request,
    session_id: UUID,
    payload: EmptyActOneCommand | None = None,
    credential: str = Depends(participant_credential),
) -> ActOneSnapshot:
    response = await run_in_threadpool(upgrade_hiring, session_id, credential)
    await publish_session_change(request, session_id)
    return response


@router.post(
    "/sessions/{session_id}/acts/1/starting-bonus/metric/apply",
    response_model=ActOneSnapshot,
)
async def apply_starting_metric_bonus(
    request: Request,
    session_id: UUID,
    payload: EmptyActOneCommand | None = None,
    credential: str = Depends(participant_credential),
) -> ActOneSnapshot:
    response = await run_in_threadpool(apply_metric_bonus, session_id, credential)
    await publish_session_change(request, session_id)
    return response


@router.post(
    "/sessions/{session_id}/acts/1/pnl/preview", response_model=PnlPreviewResult
)
def preview_first_act_pnl(
    session_id: UUID,
    payload: PnlPreviewInputs,
    credential: str = Depends(participant_credential),
) -> PnlPreviewResult:
    return preview_act_one_pnl(session_id, credential, payload)


@router.post(
    "/sessions/{session_id}/acts/1/marketing/preview",
    response_model=MarketingPreviewResult,
)
def preview_first_act_marketing(
    session_id: UUID,
    payload: MarketingPreviewInputs,
    credential: str = Depends(participant_credential),
) -> MarketingPreviewResult:
    return preview_act_one_marketing(session_id, credential, payload)
