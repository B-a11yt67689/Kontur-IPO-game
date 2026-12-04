"""Notify connected participants after a session write has committed."""

import logging
from uuid import UUID

from fastapi import Request

logger = logging.getLogger(__name__)


async def publish_session_change(request: Request, session_id: UUID) -> None:
    """Send the lobby snapshot as a signal to refresh the authenticated game view."""
    try:
        await request.app.state.lobby_hub.publish(session_id)
    except Exception:
        # The write committed before notification. The HTTP snapshot can recover it.
        logger.warning("Session notification failed after commit")
