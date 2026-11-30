"""Auth endpoints. The refresh token only ever travels in an httpOnly cookie."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, DbSession
from app.core.logging import get_request_context
from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.core.schemas import MessageResponse
from app.modules.auth import service
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MeRead,
    ResetPasswordRequest,
    TokenResponse,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter(prefix="/auth", tags=["auth"])

LimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]

FORGOT_MESSAGE = "If an account matches, a password reset link has been sent."


def _client() -> service.ClientInfo:
    ctx = get_request_context()
    return service.ClientInfo(ip=ctx.client_ip, user_agent=ctx.user_agent)


def _refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(get_settings().refresh_cookie_name)


def set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        key=s.refresh_cookie_name,
        value=token,
        max_age=s.refresh_token_expire_days * 86400,
        path=s.refresh_cookie_path,
        domain=s.cookie_domain,
        secure=s.cookie_secure,
        httponly=True,
        samesite=s.cookie_samesite,
    )


def clear_refresh_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(
        key=s.refresh_cookie_name,
        path=s.refresh_cookie_path,
        domain=s.cookie_domain,
        secure=s.cookie_secure,
        httponly=True,
        samesite=s.cookie_samesite,
    )


@router.post("/login", response_model=TokenResponse, summary="Log in (sets the refresh cookie)")
async def login(
    db: DbSession, limiter: LimiterDep, body: LoginRequest, response: Response
) -> TokenResponse:
    result = await service.login(db, limiter, body.username, body.password, _client())
    set_refresh_cookie(response, result.refresh_token)
    return await service.token_response(db, result)


@router.post(
    "/refresh", response_model=TokenResponse, summary="Rotate the refresh cookie, new access token"
)
async def refresh(db: DbSession, request: Request, response: Response) -> TokenResponse:
    result = await service.refresh(db, _refresh_cookie(request), _client())
    set_refresh_cookie(response, result.refresh_token)
    return await service.token_response(db, result)


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Log out (revokes the session)"
)
async def logout(db: DbSession, request: Request, response: Response) -> None:
    await service.logout(db, _refresh_cookie(request))
    clear_refresh_cookie(response)


@router.get("/me", response_model=MeRead, summary="Current user, permissions and context")
async def me(db: DbSession, current: CurrentUserDep) -> MeRead:
    return await service.build_me(db, current.user)


@router.post(
    "/password/forgot",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset email",
)
async def forgot_password(
    db: DbSession, limiter: LimiterDep, queue: QueueDep, body: ForgotPasswordRequest
) -> MessageResponse:
    await service.request_password_reset(db, limiter, queue, body.email_or_username, _client())
    return MessageResponse(message=FORGOT_MESSAGE)


@router.post(
    "/password/reset", response_model=MessageResponse, summary="Set a new password with a token"
)
async def reset_password(
    db: DbSession, queue: QueueDep, body: ResetPasswordRequest, response: Response
) -> MessageResponse:
    await service.reset_password(db, queue, body.token, body.new_password)
    clear_refresh_cookie(response)
    return MessageResponse(message="Your password has been reset. Please log in.")


@router.post(
    "/password/change",
    response_model=TokenResponse,
    summary="Change own password (other sessions are signed out)",
)
async def change_password(
    db: DbSession,
    queue: QueueDep,
    current: CurrentUserDep,
    body: ChangePasswordRequest,
    response: Response,
) -> TokenResponse:
    result = await service.change_password(
        db, queue, current, body.current_password, body.new_password, _client()
    )
    set_refresh_cookie(response, result.refresh_token)
    return await service.token_response(db, result)
