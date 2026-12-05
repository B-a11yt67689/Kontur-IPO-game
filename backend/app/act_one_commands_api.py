"""Participant HTTP routes for first-act decisions and the final result."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.act_one_api import participant_credential
from app.act_one_command_schemas import (
    ActOneCommand,
    ActOneCommandResponse,
    CommandVersionConflictResponse,
    ConflictResponse,
    SavedActOneResult,
)
from app.act_one_commands import (
    ActOneConflict,
    execute_act_one_command,
    read_act_one_result,
)
from app.session_events import publish_session_change

router = APIRouter()


def _conflict_response(conflict: ActOneConflict) -> JSONResponse:
    content: dict[str, str | int] = {"code": conflict.code, "detail": conflict.detail}
    if conflict.current_version is not None:
        content["current_version"] = conflict.current_version
    return JSONResponse(status_code=409, content=content)


@router.post(
    "/sessions/{session_id}/acts/1/commands",
    response_model=ActOneCommandResponse,
    responses={409: {"model": CommandVersionConflictResponse | ConflictResponse}},
)
async def post_act_one_command(
    request: Request,
    session_id: UUID,
    payload: Annotated[ActOneCommand, Body(discriminator="action")],
    credential: str = Depends(participant_credential),
) -> ActOneCommandResponse | JSONResponse:
    try:
        result, changed = await run_in_threadpool(
            execute_act_one_command, session_id, credential, payload
        )
    except ActOneConflict as conflict:
        return _conflict_response(conflict)
    if changed:
        await publish_session_change(request, session_id)
    return result


@router.get(
    "/sessions/{session_id}/acts/1/result",
    response_model=SavedActOneResult,
    responses={409: {"model": ConflictResponse}},
)
def get_act_one_result(
    session_id: UUID, credential: str = Depends(participant_credential)
) -> SavedActOneResult | JSONResponse:
    try:
        return read_act_one_result(session_id, credential)
    except ActOneConflict as conflict:
        return _conflict_response(conflict)
