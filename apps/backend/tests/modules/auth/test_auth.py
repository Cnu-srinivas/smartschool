from __future__ import annotations

import re
from datetime import timedelta

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.permissions import all_permission_keys
from app.integrations.email import EmailMessage
from app.modules.auth.models import PasswordResetToken, RefreshToken
from app.modules.users.models import UserType
from tests.factories import DEFAULT_PASSWORD, Factory, auth_headers

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
COOKIE = "refresh_token"


async def login(client: httpx.AsyncClient, username: str, password: str = DEFAULT_PASSWORD):
    return await client.post(LOGIN, json={"username": username, "password": password})


# --- Login -------------------------------------------------------------------------------


async def test_login_returns_tokens_me_and_cookie(client: httpx.AsyncClient, factory: Factory):
    user = await factory.user(permissions=["student:view"], username="teacher1", email="t@x.io")

    response = await login(client, "teacher1")

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["access_token"]
    me = body["user"]
    assert me["id"] == user.id
    assert me["user_type"] == "staff"
    assert me["permissions"] == ["student:view"]
    assert me["role"]["is_superadmin"] is False
    assert me["children"] == []
    assert me["student_id"] is None
    assert me["academic_year"]["name"]
    set_cookie = response.headers["set-cookie"]
    assert f"{COOKIE}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    assert "samesite=lax" in set_cookie.lower()


async def test_login_by_email_case_insensitive(client: httpx.AsyncClient, factory: Factory):
    await factory.user(username="Mixed.Case", email="Someone@School.test")
    assert (await login(client, "mixed.case")).status_code == 200
    assert (await login(client, "someone@school.TEST")).status_code == 200


async def test_login_wrong_password_and_unknown_user_look_the_same(
    client: httpx.AsyncClient, factory: Factory
):
    await factory.user(username="alice")
    wrong = await login(client, "alice", "nope-nope-1")
    unknown = await login(client, "nobody", "nope-nope-1")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    assert "set-cookie" not in wrong.headers


async def test_login_throttled_after_repeated_failures(client: httpx.AsyncClient, factory: Factory):
    await factory.user(username="bob")
    for _ in range(5):
        assert (await login(client, "bob", "wrong-pass-1")).status_code == 401
    locked = await login(client, "bob")  # even the right password is refused while locked
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "rate_limited"
    assert int(locked.headers["retry-after"]) > 0


async def test_disabled_account_revealed_only_with_correct_password(
    client: httpx.AsyncClient, factory: Factory
):
    await factory.user(username="gone", is_active=False)
    assert (await login(client, "gone", "wrong-pass-1")).status_code == 401
    response = await login(client, "gone")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_disabled"


async def test_superadmin_me_has_every_permission(client: httpx.AsyncClient, superadmin):
    response = await client.get(ME, headers=auth_headers(superadmin))
    assert response.status_code == 200
    me = response.json()
    assert me["role"]["is_superadmin"] is True
    assert set(me["permissions"]) == set(all_permission_keys())


async def test_me_requires_valid_token(client: httpx.AsyncClient):
    assert (await client.get(ME)).status_code == 401
    bad = await client.get(ME, headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_token"


async def test_parent_me_lists_children_with_class(client: httpx.AsyncClient, factory: Factory):
    kid1 = await factory.student(first_name="Ann", last_name="Lee")
    kid2 = await factory.student(first_name="Ben", last_name="Lee")
    guardian = await factory.guardian(children=[kid1, kid2])
    enrollment = await factory.enrollment(kid1)
    parent = await factory.user(user_type=UserType.PARENT, guardian=guardian)

    me = (await client.get(ME, headers=auth_headers(parent))).json()

    assert me["user_type"] == "parent"
    assert me["permissions"] == []
    assert me["role"] is None
    assert me["children"] == [
        {
            "student_id": kid1.id,
            "full_name": "Ann Lee",
            "class_section_label": enrollment.class_section.label,
            "enrollment_id": enrollment.id,
        },
        {"student_id": kid2.id, "full_name": "Ben Lee", "class_section_label": None,
         "enrollment_id": None},
    ]  # fmt: skip


async def test_student_me_has_student_id(client: httpx.AsyncClient, factory: Factory):
    student = await factory.student()
    user = await factory.user(user_type=UserType.STUDENT, student=student)
    me = (await client.get(ME, headers=auth_headers(user))).json()
    assert me["user_type"] == "student"
    assert me["student_id"] == student.id
    assert me["full_name"] == student.full_name


# --- Refresh / logout --------------------------------------------------------------------


async def test_refresh_rotates_cookie(client: httpx.AsyncClient, factory: Factory):
    await factory.user(username="carol")
    await login(client, "carol")
    first = client.cookies.get(COOKIE)

    response = await client.post(REFRESH)

    assert response.status_code == 200
    assert response.json()["user"]["username"] == "carol"
    second = client.cookies.get(COOKIE)
    assert second
    assert second != first


async def test_refresh_without_cookie_is_401(client: httpx.AsyncClient):
    response = await client.post(REFRESH)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_refresh_token"


async def test_reusing_rotated_token_revokes_family(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession
):
    await factory.user(username="dave")
    await login(client, "dave")
    stolen = client.cookies.get(COOKIE)
    assert (await client.post(REFRESH)).status_code == 200
    current = client.cookies.get(COOKIE)
    # Age the rotation beyond the concurrent-tab grace window.
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.revoked_reason == "rotated")
        .values(revoked_at=utcnow() - timedelta(minutes=5))
    )

    client.cookies.set(COOKIE, stolen, path="/api/v1/auth")
    assert (await client.post(REFRESH)).status_code == 401
    client.cookies.set(COOKIE, current, path="/api/v1/auth")
    assert (await client.post(REFRESH)).status_code == 401  # whole family revoked


async def test_logout_revokes_refresh_token(client: httpx.AsyncClient, factory: Factory):
    await factory.user(username="erin")
    await login(client, "erin")
    token = client.cookies.get(COOKIE)

    response = await client.post(LOGOUT)

    assert response.status_code == 204
    client.cookies.set(COOKIE, token, path="/api/v1/auth")
    assert (await client.post(REFRESH)).status_code == 401


async def test_deactivated_user_cannot_refresh(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession
):
    user = await factory.user(username="frank")
    await login(client, "frank")
    user.is_active = False
    await db.flush()
    assert (await client.post(REFRESH)).status_code == 401


# --- Password reset ----------------------------------------------------------------------


def _token_from(message: EmailMessage) -> str:
    match = re.search(r"reset-password\?token=([\w-]+)", message.text_body)
    assert match, message.text_body
    return match.group(1)


async def test_forgot_password_sends_single_use_token(
    client: httpx.AsyncClient, factory: Factory, email_outbox: list[EmailMessage]
):
    await factory.user(username="gina", email="gina@school.test")

    response = await client.post("/api/v1/auth/password/forgot", json={"email_or_username": "gina"})

    assert response.status_code == 202
    assert len(email_outbox) == 1
    assert email_outbox[0].to == ["gina@school.test"]
    assert email_outbox[0].html_body
    token = _token_from(email_outbox[0])

    reset = await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "BrandNew-456"}
    )
    assert reset.status_code == 200
    assert (await login(client, "gina", "BrandNew-456")).status_code == 200
    assert (await login(client, "gina")).status_code == 401

    again = await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "Another-789"}
    )
    assert again.status_code == 422
    assert again.json()["error"]["code"] == "invalid_reset_token"


async def test_forgot_password_unknown_account_same_response(
    client: httpx.AsyncClient, email_outbox: list[EmailMessage]
):
    response = await client.post(
        "/api/v1/auth/password/forgot", json={"email_or_username": "ghost@nowhere.test"}
    )
    assert response.status_code == 202
    assert response.json()["message"]
    assert email_outbox == []


async def test_reset_token_expires(
    client: httpx.AsyncClient,
    factory: Factory,
    db: AsyncSession,
    email_outbox: list[EmailMessage],
):
    await factory.user(username="hank", email="hank@school.test")
    await client.post("/api/v1/auth/password/forgot", json={"email_or_username": "hank"})
    token = _token_from(email_outbox[0])
    await db.execute(update(PasswordResetToken).values(expires_at=utcnow() - timedelta(seconds=1)))
    response = await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "BrandNew-456"}
    )
    assert response.status_code == 422


async def test_reset_rejects_weak_password(
    client: httpx.AsyncClient, factory: Factory, email_outbox: list[EmailMessage]
):
    await factory.user(username="ivy", email="ivy@school.test")
    await client.post("/api/v1/auth/password/forgot", json={"email_or_username": "ivy"})
    token = _token_from(email_outbox[0])
    response = await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "short"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "weak_password"


async def test_reset_revokes_existing_sessions(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession, email_outbox
):
    user = await factory.user(username="jack", email="jack@school.test")
    await login(client, "jack")
    await client.post("/api/v1/auth/password/forgot", json={"email_or_username": "jack"})
    token = _token_from(email_outbox[0])
    await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "BrandNew-456"}
    )
    active = (
        await db.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
            )
        )
    ).all()
    assert active == []


# --- Change password ---------------------------------------------------------------------


async def test_change_password(client: httpx.AsyncClient, factory: Factory):
    user = await factory.user(username="kate")
    headers = auth_headers(user)
    url = "/api/v1/auth/password/change"

    wrong = await client.post(
        url,
        headers=headers,
        json={"current_password": "not-it-123", "new_password": "BrandNew-456"},
    )
    assert wrong.status_code == 422
    assert wrong.json()["error"]["code"] == "invalid_password"

    ok = await client.post(
        url,
        headers=headers,
        json={"current_password": DEFAULT_PASSWORD, "new_password": "BrandNew-456"},
    )
    assert ok.status_code == 200
    assert ok.json()["access_token"]
    assert client.cookies.get(COOKIE)
    assert (await login(client, "kate", "BrandNew-456")).status_code == 200
