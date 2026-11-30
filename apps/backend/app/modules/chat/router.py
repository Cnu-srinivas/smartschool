"""Chat API (auto-discovered). The same endpoints exist twice:

- ``/chat/...`` for staff (``chat:view``; settings changes need ``general_setting:edit``);
- ``/portal/chat/...`` for students and parents (``require_portal_user`` + the ``chat`` portal
  feature).

Every conversation endpoint checks that the caller is a participant (404 otherwise).
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status

from app.core.deps import CurrentUser, DbSession, require_permission, require_portal_user
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.chat import service
from app.modules.chat.schemas import (
    ChatConversationRead,
    ChatDirectCreate,
    ChatFileRef,
    ChatGroupCreate,
    ChatMessageCreate,
    ChatMessageRead,
    ChatPerson,
    ChatReadMark,
    ChatReadResult,
    ChatSettingsRead,
    ChatSettingsUpdate,
    ChatUnreadCount,
    ChatUpdates,
    ChatUserKind,
)

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
SettingsEditor = Annotated[CurrentUser, Depends(require_permission("general_setting", "edit"))]


def _routes(
    prefix: str, dependency: Callable[..., Awaitable[CurrentUser]], tag: str, *, staff: bool
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    # Evaluated at definition time (no `from __future__ import annotations` in this file).
    actor = Annotated[CurrentUser, Depends(dependency)]
    who = "staff" if staff else "portal"

    @router.get(
        "/settings",
        response_model=ChatSettingsRead,
        summary=f"Chat settings and polling intervals ({who})",
    )
    async def read_settings(db: DbSession, current: actor) -> ChatSettingsRead:
        await service.guard(db, current)
        return await service.read_settings(db)

    @router.get(
        "/contacts",
        response_model=Page[ChatPerson],
        summary=f"People I may start a conversation with ({who})",
    )
    async def contacts(
        db: DbSession,
        current: actor,
        params: Params,
        kind: Annotated[ChatUserKind, Query()] = ChatUserKind.STAFF,
    ) -> Page[ChatPerson]:
        return await service.contacts(db, current, params, kind)

    @router.get(
        "/conversations",
        response_model=Page[ChatConversationRead],
        summary=f"My conversations with unread counts ({who})",
    )
    async def list_conversations(
        db: DbSession, current: actor, params: Params
    ) -> Page[ChatConversationRead]:
        return await service.list_conversations(db, current, params)

    @router.post(
        "/conversations",
        response_model=ChatConversationRead,
        status_code=status.HTTP_201_CREATED,
        responses={200: {"description": "The conversation already existed"}},
        summary=f"Open (or reuse) a 1:1 conversation ({who})",
    )
    async def open_direct(
        db: DbSession, current: actor, response: Response, body: ChatDirectCreate
    ) -> ChatConversationRead:
        conversation, created = await service.open_direct(db, current, body)
        if not created:
            response.status_code = status.HTTP_200_OK
        return conversation

    @router.get(
        "/conversations/{conversation_id}",
        response_model=ChatConversationRead,
        summary=f"One of my conversations ({who})",
    )
    async def get_conversation(
        db: DbSession, current: actor, conversation_id: int
    ) -> ChatConversationRead:
        return await service.get_conversation(db, current, conversation_id)

    @router.get(
        "/conversations/{conversation_id}/messages",
        response_model=Page[ChatMessageRead],
        summary=f"Messages, oldest first; ?after_id= for new ones, ?before_id= for history ({who})",
    )
    async def list_messages(
        db: DbSession,
        current: actor,
        conversation_id: int,
        after_id: Annotated[int | None, Query(ge=0)] = None,
        before_id: Annotated[int | None, Query(ge=1)] = None,
        limit: Annotated[int, Query(ge=1, le=service.MAX_PAGE)] = service.DEFAULT_PAGE,
    ) -> Page[ChatMessageRead]:
        return await service.list_messages(
            db, current, conversation_id, after_id=after_id, before_id=before_id, limit=limit
        )

    @router.post(
        "/conversations/{conversation_id}/messages",
        response_model=ChatMessageRead,
        status_code=status.HTTP_201_CREATED,
        summary=f"Send a message ({who})",
    )
    async def send_message(
        db: DbSession, current: actor, conversation_id: int, body: ChatMessageCreate
    ) -> ChatMessageRead:
        return await service.send_message(db, current, conversation_id, body)

    @router.post(
        "/conversations/{conversation_id}/read",
        response_model=ChatReadResult,
        summary=f"Mark messages read up to the latest (or the given id) ({who})",
    )
    async def mark_read(
        db: DbSession, current: actor, conversation_id: int, body: ChatReadMark
    ) -> ChatReadResult:
        return await service.mark_read(db, current, conversation_id, body)

    @router.get(
        "/unread-count", response_model=ChatUnreadCount, summary=f"My unread messages ({who})"
    )
    async def unread_count(db: DbSession, current: actor) -> ChatUnreadCount:
        return await service.unread_count(db, current)

    @router.get(
        "/updates",
        response_model=ChatUpdates,
        summary=f"Poll: conversations with messages newer than ?since= ({who})",
    )
    async def updates(
        db: DbSession, current: actor, since: Annotated[int, Query(ge=0)] = 0
    ) -> ChatUpdates:
        return await service.updates(db, current, since)

    @router.post(
        "/attachments",
        response_model=ChatFileRef,
        status_code=status.HTTP_201_CREATED,
        summary=f"Upload a message attachment (validated) ({who})",
    )
    async def upload_attachment(
        db: DbSession, current: actor, storage: StorageDep, file: Annotated[UploadFile, File()]
    ) -> ChatFileRef:
        return await service.upload_attachment(db, storage, current, file)

    if staff:

        @router.put(
            "/settings", response_model=ChatSettingsRead, summary="Change who may chat with whom"
        )
        async def update_settings(
            db: DbSession, actor: SettingsEditor, body: ChatSettingsUpdate
        ) -> ChatSettingsRead:
            return await service.update_settings(db, actor, body)

        @router.post(
            "/groups",
            response_model=ChatConversationRead,
            status_code=status.HTTP_201_CREATED,
            summary="Create a small group conversation (staff)",
        )
        async def create_group(
            db: DbSession, current: actor, body: ChatGroupCreate
        ) -> ChatConversationRead:
            return await service.create_group(db, current, body)

    return router


router = APIRouter()
router.include_router(_routes("/chat", require_permission("chat", "view"), "chat", staff=True))
router.include_router(_routes("/portal/chat", require_portal_user(), "portal", staff=False))
