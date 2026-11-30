"""Chat rules (legacy docs/44 §3 with its bugs fixed).

- **Who may chat with whom:** staff <-> staff always; staff <-> student when
  ``staff_student_enabled``; staff <-> parent when ``staff_parent_enabled``; never student <->
  student, parent <-> parent or student <-> parent. A portal user also needs the ``chat`` portal
  feature on for their panel, a staff user ``chat:view``, and the ``chat`` module must be on.
  Students and parents may open a conversation only with staff and only when
  ``portal_can_start``; groups are created by staff.
- **Participant check on every read and write:** a conversation that is not yours is a 404.
  The sender is always the caller (legacy trusted ``chat_to_user`` from the client); the
  timestamp is the server's.
- **Writes re-check the pair:** if a setting is switched off later, existing threads stay
  readable but become read-only (``can_send = false``, 403 ``chat_not_allowed``).
- Message bodies are plain text, stored as typed and escaped by the client (no HTML).
- Delivery is short polling: ``GET .../updates?since=<cursor>`` returns only conversations with
  messages newer than the cursor (see ``schemas.POLL_*`` for the advised intervals).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, effective_permissions, get_school_settings_row
from app.core.errors import NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, like_pattern, paginate
from app.core.storage import FileKind, Storage
from app.modules.chat.models import (
    ChatConversation,
    ChatConversationKind,
    ChatMessage,
    ChatParticipant,
    ChatSettings,
)
from app.modules.chat.schemas import (
    MAX_GROUP_MEMBERS,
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
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.roles.models import Permission, Role, RolePermission
from app.modules.settings import service as settings_service
from app.modules.users.models import User, UserType

MODULE = "chat"
FEATURE = "chat"
ATTACHMENT_CATEGORY = "chat_attachment"
ATTACHMENT_EXTENSIONS = {
    "pdf", "jpg", "jpeg", "png", "webp", "gif", "doc", "docx", "xls", "xlsx", "txt",
}  # fmt: skip
DEFAULT_PAGE = 50
MAX_PAGE = 100


# --- Settings -----------------------------------------------------------------------------------


async def _settings_row(db: AsyncSession) -> ChatSettings:
    row = (await db.execute(select(ChatSettings).order_by(ChatSettings.id).limit(1))).scalar()
    if row is None:
        row = ChatSettings(
            staff_student_enabled=True, staff_parent_enabled=False, portal_can_start=True
        )
        db.add(row)
        await db.flush()
    return row


async def read_settings(db: AsyncSession) -> ChatSettingsRead:
    return ChatSettingsRead.model_validate(await _settings_row(db))


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: ChatSettingsUpdate
) -> ChatSettingsRead:
    row = await _settings_row(db)
    fields = ["staff_student_enabled", "staff_parent_enabled", "portal_can_start"]
    before = audit.snapshot(row, fields)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is None:
            raise ValidationFailed(
                f"{key} cannot be empty", details=[{"loc": ["body", key], "msg": "required"}]
            )
        setattr(row, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "chat_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, fields)),
    )
    await db.commit()
    return ChatSettingsRead.model_validate(row)


# --- Access -------------------------------------------------------------------------------------


@dataclass
class _Policy:
    settings: ChatSettings
    modules: dict[str, bool]
    student_portal: dict[str, bool]
    parent_portal: dict[str, bool]

    @property
    def module_on(self) -> bool:
        return self.modules.get(MODULE, True)

    def portal_feature(self, kind: ChatUserKind) -> bool:
        panel = self.parent_portal if kind is ChatUserKind.PARENT else self.student_portal
        return bool(panel.get(FEATURE, False))

    def audience_on(self, kind: ChatUserKind) -> bool:
        if kind is ChatUserKind.STAFF:
            return True
        if kind is ChatUserKind.STUDENT:
            return self.settings.staff_student_enabled and self.portal_feature(kind)
        return self.settings.staff_parent_enabled and self.portal_feature(kind)


async def _policy(db: AsyncSession) -> _Policy:
    settings = await _settings_row(db)
    row = await get_school_settings_row(db)
    if row is None:
        return _Policy(settings, {}, {}, {})
    return _Policy(
        settings,
        settings_service.effective_modules(row),
        settings_service.effective_portal(row, "student"),
        settings_service.effective_portal(row, "parent"),
    )


def kind_of(user: User) -> ChatUserKind:
    return ChatUserKind(user.user_type.value)


def _active(user: User | None) -> bool:
    return user is not None and user.deleted_at is None and user.is_active


def _has_access(policy: _Policy, user: User) -> bool:
    """Can this account use chat at all?"""
    if not _active(user) or not policy.module_on:
        return False
    kind = kind_of(user)
    if kind is ChatUserKind.STAFF:
        return "chat:view" in effective_permissions(user)
    return policy.portal_feature(kind)


def pair_allowed(policy: _Policy, a: User, b: User) -> bool:
    if a.id == b.id:
        return False
    kinds = {kind_of(a), kind_of(b)}
    if ChatUserKind.STAFF not in kinds:
        return False  # portal <-> portal: never
    other = (kinds - {ChatUserKind.STAFF}) or {ChatUserKind.STAFF}
    return all(policy.audience_on(k) for k in other)


async def guard(db: AsyncSession, current: CurrentUser) -> _Policy:
    """Module toggle + (portal) feature toggle. Staff ``chat:view`` is checked by the router."""
    policy = await _policy(db)
    if not policy.module_on:
        raise PermissionDenied("Chat is not enabled", code="module_disabled")
    if current.is_portal_user and not policy.portal_feature(kind_of(current.user)):
        raise PermissionDenied("This feature is disabled for the portal", code="feature_disabled")
    return policy


# --- People -------------------------------------------------------------------------------------


async def _users(db: AsyncSession, ids: Iterable[int]) -> dict[int, User]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(select(User).where(User.id.in_(wanted)))
    return {u.id: u for u in rows.scalars()}


async def people(db: AsyncSession, users: Iterable[User]) -> dict[int, ChatPerson]:
    users = list(users)
    staff_ids = {u.staff_id for u in users if u.staff_id}
    student_ids = {u.student_id for u in users if u.student_id}
    guardian_ids = {u.guardian_id for u in users if u.guardian_id}
    staff = (
        {
            s.id: s
            for s in (await db.execute(select(Staff).where(Staff.id.in_(staff_ids)))).scalars()
        }
        if staff_ids
        else {}
    )
    students = (
        {
            s.id: s
            for s in (
                await db.execute(select(Student).where(Student.id.in_(student_ids)))
            ).scalars()
        }
        if student_ids
        else {}
    )
    labels: dict[int, str] = {}
    if student_ids:
        from app.core.deps import resolve_academic_year

        try:
            year_id: int | None = (await resolve_academic_year(db, None)).id
        except Exception:  # pragma: no cover - no current year configured
            year_id = None
        if year_id is not None:
            rows = await db.execute(
                select(Enrollment).where(
                    Enrollment.student_id.in_(student_ids), Enrollment.academic_year_id == year_id
                )
            )
            labels = {e.student_id: e.class_section.label for e in rows.scalars()}
    guardians: dict[int, Guardian] = {}
    children: dict[int, list[str]] = {}
    if guardian_ids:
        guardians = {
            g.id: g
            for g in (
                await db.execute(select(Guardian).where(Guardian.id.in_(guardian_ids)))
            ).scalars()
        }
        rows2 = await db.execute(
            select(StudentGuardian.guardian_id, Student.first_name)
            .join(Student, Student.id == StudentGuardian.student_id)
            .where(StudentGuardian.guardian_id.in_(guardian_ids), Student.deleted_at.is_(None))
            .order_by(Student.first_name)
        )
        for guardian_id, first_name in rows2:
            children.setdefault(guardian_id, []).append(first_name)
    result: dict[int, ChatPerson] = {}
    for user in users:
        kind = kind_of(user)
        name, detail = user.username, None
        if kind is ChatUserKind.STAFF and user.staff_id in staff:
            member = staff[user.staff_id]
            name = member.full_name
            detail = member.designation.name if member.designation else None
        elif kind is ChatUserKind.STUDENT and user.student_id in students:
            name = students[user.student_id].full_name
            detail = labels.get(user.student_id)
        elif kind is ChatUserKind.PARENT and user.guardian_id in guardians:
            name = guardians[user.guardian_id].display_name
            kids = children.get(user.guardian_id, [])
            detail = ", ".join(kids) if kids else None
        result[user.id] = ChatPerson(user_id=user.id, name=name, kind=kind, detail=detail)
    return result


def _staff_with_chat() -> Any:
    """SQL condition: a staff account whose role grants chat:view (or is superadmin)."""
    has_permission = (
        select(RolePermission.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            RolePermission.role_id == Role.id,
            Permission.resource == "chat",
            Permission.action == "view",
        )
        .exists()
    )
    role_ok = (
        select(Role.id)
        .where(
            Role.id == User.role_id,
            Role.is_active.is_(True),
            or_(Role.is_superadmin, has_permission),
        )
        .exists()
    )
    return and_(User.user_type == UserType.STAFF, role_ok)


async def contacts(
    db: AsyncSession, current: CurrentUser, params: PageParams, kind: ChatUserKind
) -> Page[ChatPerson]:
    policy = await guard(db, current)
    empty = Page[ChatPerson](items=[], total=0, page=params.page, size=params.size)
    me_kind = kind_of(current.user)
    if me_kind is not ChatUserKind.STAFF:
        if kind is not ChatUserKind.STAFF or not policy.settings.portal_can_start:
            return empty
        if not policy.audience_on(me_kind):
            return empty
    elif not policy.audience_on(kind):
        return empty
    stmt = select(User).where(
        User.deleted_at.is_(None), User.is_active.is_(True), User.id != current.id
    )
    term = params.search
    pattern = like_pattern(term) if term else None
    if kind is ChatUserKind.STAFF:
        stmt = stmt.join(Staff, Staff.id == User.staff_id).where(
            _staff_with_chat(), Staff.deleted_at.is_(None), Staff.is_active.is_(True)
        )
        if pattern:
            stmt = stmt.where(
                or_(
                    Staff.first_name.ilike(pattern, escape="\\"),
                    Staff.last_name.ilike(pattern, escape="\\"),
                    Staff.employee_id.ilike(pattern, escape="\\"),
                )
            )
        stmt = stmt.order_by(Staff.first_name, Staff.last_name, User.id)
    elif kind is ChatUserKind.STUDENT:
        stmt = stmt.join(Student, Student.id == User.student_id).where(
            User.user_type == UserType.STUDENT,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        if pattern:
            stmt = stmt.where(
                or_(
                    Student.first_name.ilike(pattern, escape="\\"),
                    Student.last_name.ilike(pattern, escape="\\"),
                    Student.admission_no.ilike(pattern, escape="\\"),
                )
            )
        stmt = stmt.order_by(Student.first_name, Student.last_name, User.id)
    else:
        stmt = stmt.join(Guardian, Guardian.id == User.guardian_id).where(
            User.user_type == UserType.PARENT, Guardian.deleted_at.is_(None)
        )
        if pattern:
            stmt = stmt.where(
                or_(
                    Guardian.guardian_name.ilike(pattern, escape="\\"),
                    Guardian.father_name.ilike(pattern, escape="\\"),
                    Guardian.mother_name.ilike(pattern, escape="\\"),
                )
            )
        stmt = stmt.order_by(Guardian.guardian_name, User.id)
    rows, total = await paginate(db, stmt, params)
    names = await people(db, rows)
    return Page[ChatPerson](
        items=[names[u.id] for u in rows], total=total, page=params.page, size=params.size
    )


# --- Conversations ------------------------------------------------------------------------------


def _file_ref(stored: StoredFile | None) -> ChatFileRef | None:
    if stored is None or stored.deleted_at is not None:
        return None
    url, _ = file_service.signed_url(stored.id)
    return ChatFileRef(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        url=url,
    )


async def _files(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, StoredFile]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(StoredFile).where(StoredFile.id.in_(wanted)))
    return {f.id: f for f in rows.scalars()}


def _message_read(
    message: ChatMessage,
    me: int,
    persons: dict[int, ChatPerson],
    files: dict[int, StoredFile],
) -> ChatMessageRead:
    sender = persons.get(message.sender_id) or ChatPerson(
        user_id=message.sender_id, name="?", kind=ChatUserKind.STAFF
    )
    return ChatMessageRead(
        id=message.id,
        conversation_id=message.conversation_id,
        sender=sender,
        is_mine=message.sender_id == me,
        body=message.body,
        attachment=_file_ref(files.get(message.attachment_file_id))
        if message.attachment_file_id
        else None,
        created_at=message.created_at,
    )


async def _unread_counts(
    db: AsyncSession, user_id: int, conversation_ids: Sequence[int] | None = None
) -> dict[int, int]:
    stmt = (
        select(ChatParticipant.conversation_id, func.count(ChatMessage.id))
        .join(
            ChatMessage,
            and_(
                ChatMessage.conversation_id == ChatParticipant.conversation_id,
                ChatMessage.id > func.coalesce(ChatParticipant.last_read_message_id, 0),
                ChatMessage.sender_id != ChatParticipant.user_id,
            ),
        )
        .where(ChatParticipant.user_id == user_id)
        .group_by(ChatParticipant.conversation_id)
    )
    if conversation_ids is not None:
        if not conversation_ids:
            return {}
        stmt = stmt.where(ChatParticipant.conversation_id.in_(conversation_ids))
    return {cid: int(n) for cid, n in await db.execute(stmt)}


def _can_send(
    policy: _Policy, conversation: ChatConversation, me: User, others: Sequence[User]
) -> bool:
    if not _has_access(policy, me):
        return False
    if conversation.kind is ChatConversationKind.DIRECT:
        return bool(others) and all(
            _has_access(policy, o) and pair_allowed(policy, me, o) for o in others
        )
    # Groups: the caller's own audience must still be allowed.
    return policy.audience_on(kind_of(me))


async def _reads(
    db: AsyncSession,
    policy: _Policy,
    current: CurrentUser,
    conversations: Sequence[ChatConversation],
) -> list[ChatConversationRead]:
    ids = [c.id for c in conversations]
    if not ids:
        return []
    participant_rows = (
        await db.execute(select(ChatParticipant).where(ChatParticipant.conversation_id.in_(ids)))
    ).scalars()
    members: dict[int, list[int]] = {}
    for p in participant_rows:
        members.setdefault(p.conversation_id, []).append(p.user_id)
    last_ids = [c.last_message_id for c in conversations if c.last_message_id]
    last_messages = (
        {
            m.id: m
            for m in (
                await db.execute(select(ChatMessage).where(ChatMessage.id.in_(last_ids)))
            ).scalars()
        }
        if last_ids
        else {}
    )
    users = await _users(
        db,
        {u for ms in members.values() for u in ms} | {m.sender_id for m in last_messages.values()},
    )
    persons = await people(db, users.values())
    files = await _files(db, (m.attachment_file_id for m in last_messages.values()))
    unread = await _unread_counts(db, current.id, ids)
    result: list[ChatConversationRead] = []
    for conversation in conversations:
        member_ids = sorted(members.get(conversation.id, []))
        others = [users[u] for u in member_ids if u != current.id and u in users]
        title = conversation.title or ", ".join(persons[o.id].name for o in others) or "—"
        last = last_messages.get(conversation.last_message_id or 0)
        result.append(
            ChatConversationRead(
                id=conversation.id,
                kind=conversation.kind,
                title=title,
                participants=[persons[u] for u in member_ids if u in persons],
                last_message=_message_read(last, current.id, persons, files) if last else None,
                last_message_at=conversation.last_message_at,
                unread_count=unread.get(conversation.id, 0),
                can_send=_can_send(policy, conversation, current.user, others),
                created_at=conversation.created_at,
            )
        )
    return result


def _mine_stmt(user_id: int) -> Any:
    return (
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(ChatParticipant.user_id == user_id)
    )


async def list_conversations(
    db: AsyncSession, current: CurrentUser, params: PageParams
) -> Page[ChatConversationRead]:
    """My conversations, most recent activity first (the client filters by name)."""
    policy = await guard(db, current)
    stmt = _mine_stmt(current.id).order_by(
        func.coalesce(ChatConversation.last_message_at, ChatConversation.created_at).desc(),
        ChatConversation.id.desc(),
    )
    rows, total = await paginate(db, stmt, params)
    return Page[ChatConversationRead](
        items=await _reads(db, policy, current, rows),
        total=total,
        page=params.page,
        size=params.size,
    )


async def _membership(
    db: AsyncSession, current: CurrentUser, conversation_id: int, *, lock: bool = False
) -> tuple[ChatConversation, ChatParticipant]:
    stmt = (
        select(ChatConversation, ChatParticipant)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(ChatConversation.id == conversation_id, ChatParticipant.user_id == current.id)
    )
    if lock:
        stmt = stmt.with_for_update(of=ChatParticipant)
    row = (await db.execute(stmt)).first()
    if row is None:
        # Not a participant: same answer as "does not exist".
        raise NotFound("Conversation not found")
    return row[0], row[1]


async def get_conversation(
    db: AsyncSession, current: CurrentUser, conversation_id: int
) -> ChatConversationRead:
    policy = await guard(db, current)
    conversation, _ = await _membership(db, current, conversation_id)
    return (await _reads(db, policy, current, [conversation]))[0]


async def _target(db: AsyncSession, user_id: int) -> User:
    user = await db.get(User, user_id)
    if not _active(user):
        raise NotFound("User not found")
    assert user is not None  # noqa: S101 - _active checked it
    return user


async def open_direct(
    db: AsyncSession, current: CurrentUser, data: ChatDirectCreate
) -> tuple[ChatConversationRead, bool]:
    policy = await guard(db, current)
    target = await _target(db, data.user_id)
    me = current.user
    if current.is_portal_user and not policy.settings.portal_can_start:
        raise PermissionDenied(
            "Students and parents cannot start conversations", code="chat_not_allowed"
        )
    if not _has_access(policy, target) or not pair_allowed(policy, me, target):
        raise PermissionDenied("You cannot chat with this person", code="chat_not_allowed")
    low, high = sorted((me.id, target.id))
    key = f"{low}:{high}"
    existing = (
        await db.execute(select(ChatConversation).where(ChatConversation.direct_key == key))
    ).scalar_one_or_none()
    if existing is not None:
        return (await _reads(db, policy, current, [existing]))[0], False
    conversation = ChatConversation(
        kind=ChatConversationKind.DIRECT, direct_key=key, created_by_id=me.id
    )
    try:
        async with db.begin_nested():
            db.add(conversation)
            await db.flush()
            db.add_all(
                [
                    ChatParticipant(conversation_id=conversation.id, user_id=me.id),
                    ChatParticipant(conversation_id=conversation.id, user_id=target.id),
                ]
            )
            await db.flush()
    except IntegrityError:
        # Created concurrently by the other person: reuse it.
        existing = (
            await db.execute(select(ChatConversation).where(ChatConversation.direct_key == key))
        ).scalar_one()
        return (await _reads(db, policy, current, [existing]))[0], False
    await audit.record(
        db, current, "create", "chat_conversation", conversation.id, {"with_user_id": target.id}
    )
    await db.commit()
    return (await _reads(db, policy, current, [conversation]))[0], True


async def create_group(
    db: AsyncSession, current: CurrentUser, data: ChatGroupCreate
) -> ChatConversationRead:
    policy = await guard(db, current)
    if not current.is_staff:
        raise PermissionDenied("Only staff can create group conversations")
    member_ids = [u for u in dict.fromkeys(data.user_ids) if u != current.id]
    if not member_ids:
        raise ValidationFailed(
            "Add at least one other member",
            details=[{"loc": ["body", "user_ids"], "msg": "no other members"}],
        )
    if len(member_ids) > MAX_GROUP_MEMBERS:  # pragma: no cover - schema limits the list
        raise ValidationFailed(f"A group can have at most {MAX_GROUP_MEMBERS} members")
    users = await _users(db, member_ids)
    refused = [
        u
        for u in member_ids
        if u not in users
        or not _has_access(policy, users[u])
        or not pair_allowed(policy, current.user, users[u])
    ]
    if refused:
        raise ValidationFailed(
            "Some people cannot be added to a chat with you",
            code="chat_not_allowed",
            details=[{"loc": ["body", "user_ids"], "msg": f"not allowed: {refused}"}],
        )
    conversation = ChatConversation(
        kind=ChatConversationKind.GROUP, title=data.title, created_by_id=current.id
    )
    db.add(conversation)
    await db.flush()
    db.add(ChatParticipant(conversation_id=conversation.id, user_id=current.id, is_admin=True))
    db.add_all(ChatParticipant(conversation_id=conversation.id, user_id=u) for u in member_ids)
    await db.flush()
    await audit.record(
        db,
        current,
        "create",
        "chat_conversation",
        conversation.id,
        {"kind": "group", "title": data.title, "members": member_ids},
    )
    await db.commit()
    return (await _reads(db, policy, current, [conversation]))[0]


# --- Messages -----------------------------------------------------------------------------------


async def list_messages(
    db: AsyncSession,
    current: CurrentUser,
    conversation_id: int,
    *,
    after_id: int | None,
    before_id: int | None,
    limit: int,
) -> Page[ChatMessageRead]:
    await guard(db, current)
    conversation, _ = await _membership(db, current, conversation_id)
    limit = max(1, min(limit, MAX_PAGE))
    base = select(ChatMessage).where(ChatMessage.conversation_id == conversation.id)
    if after_id is not None:
        rows = list(
            (
                await db.execute(
                    base.where(ChatMessage.id > after_id).order_by(ChatMessage.id).limit(limit)
                )
            ).scalars()
        )
    else:
        stmt = base
        if before_id is not None:
            stmt = stmt.where(ChatMessage.id < before_id)
        rows = list((await db.execute(stmt.order_by(ChatMessage.id.desc()).limit(limit))).scalars())
        rows.reverse()
    total = int(
        (
            await db.execute(
                select(func.count(ChatMessage.id)).where(
                    ChatMessage.conversation_id == conversation.id
                )
            )
        ).scalar_one()
    )
    users = await _users(db, {m.sender_id for m in rows})
    persons = await people(db, users.values())
    files = await _files(db, (m.attachment_file_id for m in rows))
    return Page[ChatMessageRead](
        items=[_message_read(m, current.id, persons, files) for m in rows],
        total=total,
        page=1,
        size=limit,
    )


async def send_message(
    db: AsyncSession, current: CurrentUser, conversation_id: int, data: ChatMessageCreate
) -> ChatMessageRead:
    policy = await guard(db, current)
    conversation, participant = await _membership(db, current, conversation_id, lock=True)
    member_ids = (
        await db.execute(
            select(ChatParticipant.user_id).where(
                ChatParticipant.conversation_id == conversation.id
            )
        )
    ).scalars()
    others = list((await _users(db, (u for u in member_ids if u != current.id))).values())
    if not _can_send(policy, conversation, current.user, others):
        raise PermissionDenied(
            "Messages can no longer be sent in this conversation", code="chat_not_allowed"
        )
    if data.attachment_file_id is not None:
        stored = await db.get(StoredFile, data.attachment_file_id)
        if (
            stored is None
            or stored.deleted_at is not None
            or stored.category != ATTACHMENT_CATEGORY
            or stored.uploaded_by_id != current.id
        ):
            raise ValidationFailed(
                "Unknown attachment",
                details=[{"loc": ["body", "attachment_file_id"], "msg": "not found"}],
            )
    message = ChatMessage(
        conversation_id=conversation.id,
        sender_id=current.id,
        body=data.body.strip(),
        attachment_file_id=data.attachment_file_id,
    )
    db.add(message)
    await db.flush()
    await db.refresh(message, attribute_names=["created_at"])
    conversation.last_message_id = message.id
    conversation.last_message_at = message.created_at
    participant.last_read_message_id = message.id
    await audit.record(
        db,
        current,
        "send",
        "chat_message",
        message.id,
        {
            "conversation_id": conversation.id,
            "length": len(message.body),
            "attachment_file_id": data.attachment_file_id,
        },
    )
    await db.commit()
    users = await _users(db, [current.id])
    persons = await people(db, users.values())
    files = await _files(db, [message.attachment_file_id])
    return _message_read(message, current.id, persons, files)


async def mark_read(
    db: AsyncSession, current: CurrentUser, conversation_id: int, data: ChatReadMark
) -> ChatReadResult:
    """Move my read cursor forward (idempotent; the cursor is the record, not audited)."""
    await guard(db, current)
    conversation, participant = await _membership(db, current, conversation_id, lock=True)
    target = conversation.last_message_id
    if data.last_message_id is not None and target is not None:
        target = min(data.last_message_id, target)
    if target is not None and (participant.last_read_message_id or 0) < target:
        participant.last_read_message_id = target
        await db.commit()
    unread = (await _unread_counts(db, current.id, [conversation.id])).get(conversation.id, 0)
    return ChatReadResult(
        conversation_id=conversation.id,
        last_read_message_id=participant.last_read_message_id,
        unread_count=unread,
    )


async def unread_count(db: AsyncSession, current: CurrentUser) -> ChatUnreadCount:
    await guard(db, current)
    counts = await _unread_counts(db, current.id)
    return ChatUnreadCount(
        total=sum(counts.values()), conversations=sum(1 for n in counts.values() if n)
    )


async def updates(db: AsyncSession, current: CurrentUser, since: int) -> ChatUpdates:
    """Cheap poll: conversations with a message newer than ``since`` (a message id)."""
    policy = await guard(db, current)
    newest = (
        await db.execute(
            select(func.max(ChatConversation.last_message_id))
            .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
            .where(ChatParticipant.user_id == current.id)
        )
    ).scalar()
    cursor = max(int(newest or 0), since)
    changed: list[ChatConversation] = []
    if since < cursor:
        changed = list(
            (
                await db.execute(
                    _mine_stmt(current.id)
                    .where(ChatConversation.last_message_id > since)
                    .order_by(ChatConversation.last_message_id.desc())
                    .limit(50)
                )
            ).scalars()
        )
    counts = await _unread_counts(db, current.id)
    return ChatUpdates(
        cursor=cursor,
        conversations=await _reads(db, policy, current, changed),
        unread_total=sum(counts.values()),
    )


async def upload_attachment(
    db: AsyncSession, storage: Storage, current: CurrentUser, upload: UploadFile
) -> ChatFileRef:
    await guard(db, current)
    stored = await file_service.save_upload(
        db,
        storage,
        current,
        upload,
        kind=FileKind.ANY,
        category=ATTACHMENT_CATEGORY,
        allowed_extensions=ATTACHMENT_EXTENSIONS,
    )
    await db.commit()
    ref = _file_ref(stored)
    assert ref is not None  # noqa: S101 - just stored
    return ref
