"""Invitee side of invitations (M5.2). The token travels in request bodies
(never URLs) and is matched by hash."""

from fastapi import APIRouter, Request, Response, status

from app.api.auth import _token_response
from app.api.deps import AppSettings, CurrentPrincipal, DbSession
from app.api.rate_limits import guard_register
from app.schemas.admin import InvitationLookup, InvitationRegister, InvitationToken
from app.schemas.auth import MeResponse, TokenResponse
from app.services import auth as auth_service
from app.services.admin import invitations

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.post("/lookup", response_model=InvitationLookup)
def lookup(body: InvitationToken, db: DbSession):
    """What an invitation is for, so the accept page can explain it."""
    return invitations.lookup(db, body.token)


@router.post("/accept", response_model=MeResponse)
def accept(body: InvitationToken, principal: CurrentPrincipal, db: DbSession):
    """Accept while signed in. The account's email must match the invitation."""
    invitations.accept(db, principal.user, principal.session, body.token)
    return auth_service.build_me(db, principal.user, principal.session)


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=TokenResponse)
def register(body: InvitationRegister, request: Request, response: Response, db: DbSession, settings: AppSettings):
    """Create an account for the invited email and join in one step."""
    guard_register(request, settings)
    tokens = invitations.register(db, settings, body.token, body.full_name, body.password, request.headers.get("user-agent"))
    return _token_response(db, settings, response, tokens)
