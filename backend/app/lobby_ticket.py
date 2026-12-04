"""Short-lived browser credentials restricted to a single lobby."""

import hmac
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from fastapi import HTTPException

from app.auth import ALGORITHM

BROWSER_LOBBY_PROTOCOL = "ipo-lobby-v1"
LOBBY_TICKET_PREFIX = "ticket."
LOBBY_TICKET_SECONDS = 30


def _signing_key() -> bytes:
    key = os.environ.get("JWT_SIGNING_KEY", "").encode("utf-8")
    if not key.strip() or len(key) < 32:
        raise HTTPException(status_code=503, detail="Lobby tickets unavailable")
    return hmac.digest(key, BROWSER_LOBBY_PROTOCOL.encode("ascii"), "sha256")


def create_lobby_ticket(session_id: UUID, participant_id: UUID) -> str:
    return jwt.encode(
        {
            "aud": BROWSER_LOBBY_PROTOCOL,
            "sub": str(participant_id),
            "session_id": str(session_id),
            "exp": datetime.now(UTC) + timedelta(seconds=LOBBY_TICKET_SECONDS),
            "jti": str(uuid4()),
        },
        _signing_key(),
        algorithm=ALGORITHM,
    )


def lobby_ticket_participant(ticket: str, session_id: UUID) -> UUID | None:
    try:
        claims = jwt.decode(
            ticket,
            _signing_key(),
            algorithms=[ALGORITHM],
            audience=BROWSER_LOBBY_PROTOCOL,
            options={"require": ["aud", "sub", "session_id", "exp", "jti"]},
        )
        if claims["session_id"] == str(session_id):
            return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        pass
    return None
