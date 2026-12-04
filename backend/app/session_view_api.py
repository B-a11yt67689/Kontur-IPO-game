"""HTTP route for restoring a participant's current game state."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.act_one_api import participant_credential
from app.session_view import SessionStateView, read_session_state

router = APIRouter()


@router.get("/sessions/{session_id}/state", response_model=SessionStateView)
def get_session_state(
    session_id: UUID,
    response: Response,
    credential: str = Depends(participant_credential),
) -> SessionStateView:
    response.headers["Cache-Control"] = "no-store"
    return read_session_state(session_id, credential)
