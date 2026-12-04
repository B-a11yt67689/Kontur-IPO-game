"""Minimal HTTP service for the IPO learning game."""

import asyncio
import hashlib
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID
from weakref import WeakValueDictionary

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect

from app.act_one_api import router as act_one_router
from app.act_one_commands_api import router as act_one_commands_router
from app.auth import login_token, require_admin, unauthorized
from app.database import create_database_engine, transaction
from app.dev_cors import configure_dev_cors
from app.lobby_ticket import (
    BROWSER_LOBBY_PROTOCOL,
    LOBBY_TICKET_PREFIX,
    LOBBY_TICKET_SECONDS,
    create_lobby_ticket,
    lobby_ticket_participant,
)
from app.models import GameSession, Participant, RoleAssignment
from app.schemas import (
    CaptainAssign,
    CaptainAssigned,
    LobbyParticipant,
    LobbySnapshot,
    LobbyTicket,
    LoginRequest,
    LoginResponse,
    ParticipantIdentity,
    ParticipantJoin,
    ParticipantJoined,
    PreparationRoles,
    PreparationSnapshot,
    RoleAssign,
    RoleAssigned,
    RoleCode,
    SessionCreate,
    SessionCreated,
)
from app.session_events import publish_session_change
from app.session_view_api import router as session_view_router


def _get_lobby_snapshot(
    session_id: UUID,
    credential: str | None = None,
    *,
    participant_id: UUID | None = None,
) -> LobbySnapshot:
    credential_digest = (
        hashlib.sha256(credential.encode("utf-8")).hexdigest()
        if credential is not None
        else None
    )
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                game = session.get(GameSession, session_id)
                if game is None:
                    raise HTTPException(status_code=404, detail="Session not found")
                if credential_digest is not None or participant_id is not None:
                    identity_filter = (
                        Participant.id == participant_id
                        if participant_id is not None
                        else Participant.credential_digest == credential_digest
                    )
                    participant = session.scalar(
                        select(Participant.id).where(
                            Participant.session_id == session_id,
                            identity_filter,
                        )
                    )
                    if participant is None:
                        raise HTTPException(
                            status_code=401,
                            detail="Invalid participant credentials",
                            headers={"WWW-Authenticate": "Bearer"},
                        )
                participants = session.scalars(
                    select(Participant)
                    .where(Participant.session_id == session_id)
                    .order_by(Participant.created_at, Participant.id)
                ).all()
                response = LobbySnapshot(
                    id=game.id,
                    name=game.name,
                    status=game.status,
                    participants=[
                        LobbyParticipant.model_validate(item) for item in participants
                    ],
                )
            return response
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Lobby lookup unavailable"
        ) from None


@dataclass
class LobbyConnection:
    websocket: WebSocket
    handler_task: asyncio.Task | None
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    last_revision: int = -1
    active: bool = True


@dataclass
class SessionConnections:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    snapshot_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    revision: int = 0
    connections: dict[WebSocket, LobbyConnection] = field(default_factory=dict)


class LobbyHub:
    """Keep connected sockets current with committed lobby snapshots."""

    send_timeout = 1.0
    close_timeout = 1.0

    def __init__(self) -> None:
        self._registry_lock = asyncio.Lock()
        self._sessions: WeakValueDictionary[UUID, SessionConnections] = (
            WeakValueDictionary()
        )

    async def _session(
        self, session_id: UUID, *, create: bool
    ) -> SessionConnections | None:
        async with self._registry_lock:
            connections = self._sessions.get(session_id)
            if connections is None and create:
                connections = SessionConnections()
                self._sessions[session_id] = connections
            return connections

    async def _send(
        self, connection: LobbyConnection, payload: dict, revision: int
    ) -> bool:
        try:
            async with asyncio.timeout(self.send_timeout):
                await connection.ready.wait()
                async with connection.send_lock:
                    if not connection.active or revision <= connection.last_revision:
                        return True
                    await connection.websocket.send_json(payload)
                    connection.last_revision = revision
        except (OSError, RuntimeError, TimeoutError, WebSocketDisconnect):
            return False
        return True

    async def _snapshot(
        self, session_id: UUID, connections: SessionConnections
    ) -> tuple[LobbySnapshot, int]:
        async with connections.snapshot_lock:
            snapshot = await run_in_threadpool(_get_lobby_snapshot, session_id)
            connections.revision += 1
            return snapshot, connections.revision

    async def _remove_if_current(
        self, connections: SessionConnections, connection: LobbyConnection
    ) -> bool:
        async with connections.lock:
            if connections.connections.get(connection.websocket) is not connection:
                return False
            connections.connections.pop(connection.websocket)
            connection.active = False
            return True

    async def _cancel_handler(self, connection: LobbyConnection) -> None:
        current_task = asyncio.current_task()
        if (
            connection.handler_task is not None
            and connection.handler_task is not current_task
        ):
            connection.handler_task.cancel()

    async def _initial_send(
        self, connection: LobbyConnection, payload: dict, revision: int
    ) -> bool:
        try:
            async with connection.send_lock:
                async with asyncio.timeout(self.send_timeout):
                    await connection.websocket.send_json(payload)
                    connection.last_revision = revision
        except (OSError, RuntimeError, TimeoutError, WebSocketDisconnect):
            return False
        finally:
            connection.ready.set()
        return True

    async def _close(
        self,
        websocket: WebSocket,
        *,
        code: int = 1011,
        reason: str = "Lobby send timed out",
    ) -> None:
        try:
            await asyncio.wait_for(
                websocket.close(code=code, reason=reason),
                timeout=self.close_timeout,
            )
        except (OSError, RuntimeError, TimeoutError, WebSocketDisconnect):
            pass

    async def connect(
        self,
        websocket: WebSocket,
        session_id: UUID,
        handler_task: asyncio.Task | None = None,
        *,
        subprotocol: str | None = None,
    ) -> tuple[SessionConnections, LobbyConnection]:
        connections = await self._session(session_id, create=True)
        assert connections is not None
        connection = LobbyConnection(websocket, handler_task)
        await websocket.accept(subprotocol=subprotocol)
        async with connections.lock:
            connections.connections[websocket] = connection
        try:
            snapshot, revision = await self._snapshot(session_id, connections)
            sent = await self._initial_send(
                connection, snapshot.model_dump(mode="json"), revision
            )
        except BaseException:
            connection.ready.set()
            removed = await self._remove_if_current(connections, connection)
            if removed:
                await self._cancel_handler(connection)
            raise
        if not sent:
            removed = await self._remove_if_current(connections, connection)
            if removed:
                await self._cancel_handler(connection)
            raise HTTPException(status_code=503, detail="Lobby unavailable")
        return connections, connection

    async def publish(self, session_id: UUID) -> None:
        connections = await self._session(session_id, create=False)
        if connections is None:
            return
        timed_out: list[LobbyConnection] = []
        async with connections.lock:
            active = tuple(connections.connections.values())
        if not active:
            return
        snapshot, revision = await self._snapshot(session_id, connections)
        payload = snapshot.model_dump(mode="json")
        results = await asyncio.gather(
            *(self._send(connection, payload, revision) for connection in active)
        )
        for connection, sent in zip(active, results, strict=True):
            if not sent:
                if await self._remove_if_current(connections, connection):
                    timed_out.append(connection)
        for connection in timed_out:
            await self._cancel_handler(connection)
        await asyncio.gather(
            *(self._close(connection.websocket) for connection in timed_out)
        )

    async def disconnect(
        self, websocket: WebSocket, connections: SessionConnections
    ) -> None:
        async with connections.lock:
            connection = connections.connections.pop(websocket, None)
            if connection is not None:
                connection.active = False


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.lobby_hub = LobbyHub()
    yield


app = FastAPI(lifespan=lifespan)
configure_dev_cors(app)
app.include_router(act_one_router)
app.include_router(act_one_commands_router)
app.include_router(session_view_router)
participant_bearer = HTTPBearer(auto_error=False)


@app.exception_handler(RequestValidationError)
async def safe_validation(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Never reflect credentials, even in malformed JSON or missing-field errors."""
    if request.url.path == "/auth/login":
        return JSONResponse(
            status_code=422, content={"detail": "Invalid login request"}
        )
    route = request.scope.get("route")
    if getattr(route, "path", None) in {
        "/sessions/{session_id}/acts/1/start",
        "/sessions/{session_id}/acts/1/hiring/upgrade",
        "/sessions/{session_id}/acts/1/commands",
        "/sessions/{session_id}/acts/1/pnl/preview",
        "/sessions/{session_id}/acts/1/marketing/preview",
    }:
        return JSONResponse(
            status_code=422, content={"detail": "Invalid act one request"}
        )
    return await request_validation_exception_handler(request, exc)


@app.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest) -> LoginResponse:
    return LoginResponse(
        access_token=login_token(payload.username, payload.password.get_secret_value())
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the HTTP process is responding."""
    return {"status": "ok"}


@app.post(
    "/sessions",
    status_code=201,
    response_model=SessionCreated,
    dependencies=[Depends(require_admin)],
)
def create_session(payload: SessionCreate) -> SessionCreated:
    """Create a session as the administrator; return only after commit."""
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                game = GameSession(name=payload.name)
                session.add(game)
                session.flush()
                # Snapshot defaults before commit expires the ORM object.
                response = SessionCreated.model_validate(game)
            return response
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Session creation unavailable"
        ) from None


def _start_preparation(session_id: UUID) -> SessionCreated:
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                game = session.scalar(
                    select(GameSession)
                    .where(GameSession.id == session_id)
                    .with_for_update()
                )
                if game is None:
                    raise HTTPException(status_code=404, detail="Session not found")
                if game.status == "lobby":
                    game.status = "preparation"
                    session.flush()
                elif game.status != "preparation":
                    raise HTTPException(
                        status_code=409, detail="Session cannot start preparation"
                    )
                response = SessionCreated.model_validate(game)
            return response
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Preparation start unavailable"
        ) from None


@app.post(
    "/sessions/{session_id}/preparation/start",
    response_model=SessionCreated,
    dependencies=[Depends(require_admin)],
)
async def start_preparation(request: Request, session_id: UUID) -> SessionCreated:
    """Start preparation once and publish its snapshot on every successful retry."""
    response = await run_in_threadpool(_start_preparation, session_id)
    await publish_session_change(request, session_id)
    return response


@app.get("/sessions/{session_id}/preparation", response_model=PreparationSnapshot)
def get_preparation(
    session_id: UUID,
    credentials: HTTPAuthorizationCredentials | None = Depends(participant_bearer),
) -> PreparationSnapshot:
    """Read the session, roster and assignments from one PostgreSQL snapshot."""
    if credentials is None:
        raise unauthorized()
    credential_digest = hashlib.sha256(
        credentials.credentials.encode("utf-8")
    ).hexdigest()
    is_member = (
        select(Participant.id)
        .where(
            Participant.session_id == GameSession.id,
            Participant.credential_digest == credential_digest,
        )
        .correlate(GameSession)
        .exists()
    )
    # One SELECT gives the authorization check and all returned data one snapshot.
    statement = (
        select(
            GameSession.id.label("session_id"),
            GameSession.name,
            GameSession.status,
            GameSession.captain_participant_id,
            Participant.id.label("participant_id"),
            Participant.display_name,
            RoleAssignment.role_code,
        )
        .join(Participant, Participant.session_id == GameSession.id)
        .outerjoin(
            RoleAssignment,
            and_(
                RoleAssignment.session_id == Participant.session_id,
                RoleAssignment.participant_id == Participant.id,
            ),
        )
        .where(GameSession.id == session_id, is_member)
        .order_by(Participant.created_at, Participant.id)
    )
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                rows = session.execute(statement).all()
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Preparation lookup unavailable"
        ) from None

    if not rows:
        raise unauthorized()
    game = rows[0]
    if game.status != "preparation":
        raise HTTPException(status_code=409, detail="Session is not in preparation")
    role_owners = {
        row.role_code: row.participant_id for row in rows if row.role_code is not None
    }
    return PreparationSnapshot(
        id=game.session_id,
        name=game.name,
        status=game.status,
        participants=[
            LobbyParticipant(id=row.participant_id, display_name=row.display_name)
            for row in rows
        ],
        captain_participant_id=game.captain_participant_id,
        roles=PreparationRoles(
            cto=role_owners.get("cto"),
            cmo=role_owners.get("cmo"),
            people=role_owners.get("people"),
            cfo=role_owners.get("cfo"),
        ),
    )


def _assign_captain(session_id: UUID, payload: CaptainAssign) -> CaptainAssigned:
    """Assign a joined participant while the session is in preparation."""
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                game = session.scalar(
                    select(GameSession)
                    .where(GameSession.id == session_id)
                    .with_for_update()
                )
                if game is None:
                    raise HTTPException(status_code=404, detail="Session not found")
                if game.status != "preparation":
                    raise HTTPException(
                        status_code=409, detail="Session is not in preparation"
                    )
                participant_id = session.scalar(
                    select(Participant.id).where(
                        Participant.session_id == session_id,
                        Participant.id == payload.participant_id,
                    )
                )
                if participant_id is None:
                    raise HTTPException(status_code=404, detail="Participant not found")
                if game.captain_participant_id != participant_id:
                    game.captain_participant_id = participant_id
                response = CaptainAssigned(
                    session_id=game.id,
                    captain_participant_id=participant_id,
                )
            return response
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Captain assignment unavailable"
        ) from None


@app.put(
    "/sessions/{session_id}/preparation/captain",
    response_model=CaptainAssigned,
    dependencies=[Depends(require_admin)],
)
async def assign_captain(
    request: Request, session_id: UUID, payload: CaptainAssign
) -> CaptainAssigned:
    response = await run_in_threadpool(_assign_captain, session_id, payload)
    await publish_session_change(request, session_id)
    return response


def _assign_role(
    session_id: UUID,
    role_code: RoleCode,
    payload: RoleAssign,
    credential: str,
) -> RoleAssigned:
    """Let a joined participant claim their own role during preparation."""
    credential_digest = hashlib.sha256(credential.encode("utf-8")).hexdigest()
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                participant_id = session.scalar(
                    select(Participant.id).where(
                        Participant.session_id == session_id,
                        Participant.credential_digest == credential_digest,
                    )
                )
                if participant_id is None:
                    raise unauthorized()
                if participant_id != payload.participant_id:
                    raise HTTPException(
                        status_code=403,
                        detail="Participants can only choose their own role",
                    )
                # Serialize claims and phase checks on the same session row.
                status = session.scalar(
                    select(GameSession.status)
                    .where(GameSession.id == session_id)
                    .with_for_update()
                )
                if status is None:
                    raise unauthorized()
                if status != "preparation":
                    raise HTTPException(
                        status_code=409, detail="Session is not in preparation"
                    )
                assignment = session.scalar(
                    select(RoleAssignment).where(
                        RoleAssignment.session_id == session_id,
                        or_(
                            RoleAssignment.role_code == role_code,
                            RoleAssignment.participant_id == participant_id,
                        ),
                    )
                )
                if assignment is None:
                    session.add(
                        RoleAssignment(
                            session_id=session_id,
                            role_code=role_code,
                            participant_id=participant_id,
                        )
                    )
                elif (
                    assignment.role_code != role_code
                    or assignment.participant_id != participant_id
                ):
                    raise HTTPException(
                        status_code=409, detail="Role or participant already assigned"
                    )
            return RoleAssigned(
                session_id=session_id,
                role_code=role_code,
                participant_id=participant_id,
            )
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Role assignment unavailable"
        ) from None


@app.put(
    "/sessions/{session_id}/preparation/roles/{role_code}",
    response_model=RoleAssigned,
)
async def assign_role(
    request: Request,
    session_id: UUID,
    role_code: RoleCode,
    payload: RoleAssign,
    credentials: HTTPAuthorizationCredentials | None = Depends(participant_bearer),
) -> RoleAssigned:
    if credentials is None:
        raise unauthorized()
    response = await run_in_threadpool(
        _assign_role, session_id, role_code, payload, credentials.credentials
    )
    await publish_session_change(request, session_id)
    return response


def _join_participant(session_id: UUID, payload: ParticipantJoin) -> ParticipantJoined:
    credential = secrets.token_urlsafe(32)
    credential_digest = hashlib.sha256(credential.encode("utf-8")).hexdigest()
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                if session.get(GameSession, session_id) is None:
                    raise HTTPException(status_code=404, detail="Session not found")
                participant = Participant(
                    session_id=session_id,
                    display_name=payload.display_name,
                    credential_digest=credential_digest,
                )
                session.add(participant)
                session.flush()
                response = ParticipantJoined(
                    id=participant.id,
                    display_name=participant.display_name,
                    participant_credential=credential,
                )
        finally:
            engine.dispose()
        return response
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Participant join unavailable"
        ) from None


@app.post(
    "/sessions/{session_id}/participants",
    status_code=201,
    response_model=ParticipantJoined,
)
async def join_session(
    request: Request, session_id: UUID, payload: ParticipantJoin
) -> ParticipantJoined:
    """Create distinct membership and publish the committed lobby update."""
    response = await run_in_threadpool(_join_participant, session_id, payload)
    await publish_session_change(request, session_id)
    return response


@app.get(
    "/sessions/{session_id}/participants/me",
    response_model=ParticipantIdentity,
)
def get_my_participant(
    session_id: UUID,
    credentials: HTTPAuthorizationCredentials | None = Depends(participant_bearer),
) -> ParticipantIdentity:
    """Restore membership only when its session-scoped credential is supplied."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid participant credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    credential_digest = hashlib.sha256(
        credentials.credentials.encode("utf-8")
    ).hexdigest()
    try:
        engine = create_database_engine()
        try:
            with transaction(engine) as session:
                participant = session.scalar(
                    select(Participant).where(
                        Participant.session_id == session_id,
                        Participant.credential_digest == credential_digest,
                    )
                )
                if participant is None:
                    raise HTTPException(
                        status_code=401,
                        detail="Invalid participant credentials",
                        headers={"WWW-Authenticate": "Bearer"},
                    )
                response = ParticipantIdentity.model_validate(participant)
            return response
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError):
        raise HTTPException(
            status_code=503, detail="Participant lookup unavailable"
        ) from None


@app.get("/sessions/{session_id}/lobby", response_model=LobbySnapshot)
def get_lobby(
    session_id: UUID,
    credentials: HTTPAuthorizationCredentials | None = Depends(participant_bearer),
) -> LobbySnapshot:
    """Return an authenticated snapshot of the session's current lobby state."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid participant credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _get_lobby_snapshot(session_id, credentials.credentials)


@app.post("/sessions/{session_id}/lobby/ws-ticket", response_model=LobbyTicket)
def issue_lobby_ticket(
    session_id: UUID,
    response: Response,
    participant: ParticipantIdentity = Depends(get_my_participant),
) -> LobbyTicket:
    """Exchange the participant's HTTP credential for a browser lobby ticket."""
    ticket = create_lobby_ticket(session_id, participant.id)
    response.headers["Cache-Control"] = "no-store"
    return LobbyTicket(ticket=ticket, expires_in=LOBBY_TICKET_SECONDS)


def _websocket_participant_credential(websocket: WebSocket) -> str | None:
    authorization = websocket.headers.get("authorization")
    offered = [
        protocol.removeprefix("ipo-participant.")
        for protocol in websocket.scope.get("subprotocols", [])
        if protocol.startswith("ipo-participant.")
    ]
    if authorization is not None and offered:
        return None
    if authorization is not None:
        scheme, separator, credential = authorization.partition(" ")
        if scheme.casefold() == "bearer" and separator and credential:
            return credential
        return None
    if len(offered) == 1 and offered[0]:
        return offered[0]
    return None


def _authorize_lobby_websocket(websocket: WebSocket, session_id: UUID) -> str | None:
    protocols = websocket.scope.get("subprotocols", [])
    tickets = [
        protocol.removeprefix(LOBBY_TICKET_PREFIX)
        for protocol in protocols
        if protocol.startswith(LOBBY_TICKET_PREFIX)
    ]
    if tickets or BROWSER_LOBBY_PROTOCOL in protocols:
        if (
            protocols.count(BROWSER_LOBBY_PROTOCOL) != 1
            or len(tickets) != 1
            or websocket.headers.get("authorization") is not None
            or any(protocol.startswith("ipo-participant.") for protocol in protocols)
        ):
            raise unauthorized()
        participant_id = lobby_ticket_participant(tickets[0], session_id)
        if participant_id is None:
            raise unauthorized()
        _get_lobby_snapshot(session_id, participant_id=participant_id)
        return BROWSER_LOBBY_PROTOCOL

    credential = _websocket_participant_credential(websocket)
    if credential is None:
        raise unauthorized()
    _get_lobby_snapshot(session_id, credential)
    return None


@app.websocket("/sessions/{session_id}/lobby/ws")
async def lobby_websocket(websocket: WebSocket, session_id: UUID) -> None:
    hub: LobbyHub = websocket.app.state.lobby_hub
    try:
        subprotocol = await run_in_threadpool(
            _authorize_lobby_websocket, websocket, session_id
        )
    except HTTPException:
        await hub._close(websocket, code=1008, reason="Invalid participant credentials")
        return

    try:
        connections, _ = await hub.connect(
            websocket, session_id, asyncio.current_task(), subprotocol=subprotocol
        )
    except HTTPException:
        await hub._close(websocket, reason="Lobby unavailable")
        return
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            await hub._close(
                websocket, code=1003, reason="Client messages are not supported"
            )
            break
    finally:
        cleanup = asyncio.create_task(hub.disconnect(websocket, connections))
        try:
            await asyncio.shield(cleanup)
        except asyncio.CancelledError:
            await cleanup
            raise
