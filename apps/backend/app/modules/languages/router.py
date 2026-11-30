"""Language endpoints. ``/languages/enabled`` and ``/languages/{code}/messages`` are public
(the login page and the frontend message loader need them) and cache-friendly."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.core.deps import CurrentUser, CurrentUserDep, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.schemas import MessageResponse
from app.modules.languages import service
from app.modules.languages.schemas import (
    EnabledLanguages,
    LanguageCreate,
    LanguageDefaultUpdate,
    LanguagePreferenceRead,
    LanguagePreferenceUpdate,
    LanguageRead,
    LanguageUpdate,
    LocaleMessages,
    TranslationOverrideRead,
    TranslationOverrideUpsert,
)

router = APIRouter(prefix="/languages", tags=["languages"])
Params = Annotated[PageParams, Depends(page_params)]
LangView = Annotated[CurrentUser, Depends(require_permission("language", "view"))]
LangAdd = Annotated[CurrentUser, Depends(require_permission("language", "add"))]
LangEdit = Annotated[CurrentUser, Depends(require_permission("language", "edit"))]
LangDelete = Annotated[CurrentUser, Depends(require_permission("language", "delete"))]
PUBLIC_CACHE = "public, max-age=60, stale-while-revalidate=300"


# Static paths first (before /{language_id}).


@router.get(
    "/enabled",
    response_model=EnabledLanguages,
    summary="Languages offered in the switchers (public)",
)
async def enabled_languages(db: DbSession, response: Response) -> EnabledLanguages:
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return await service.enabled_languages(db)


@router.get(
    "/me",
    response_model=LanguagePreferenceRead,
    summary="My language preference",
)
async def my_language(db: DbSession, current: CurrentUserDep) -> LanguagePreferenceRead:
    return await service.read_preference(db, current)


@router.put(
    "/me",
    response_model=LanguagePreferenceRead,
    summary="Choose my language (staff need language_switcher:view)",
)
async def set_my_language(
    db: DbSession, current: CurrentUserDep, body: LanguagePreferenceUpdate
) -> LanguagePreferenceRead:
    return await service.update_preference(db, current, body)


@router.put("/default", response_model=LanguageRead, summary="Set the school default language")
async def set_default_language(
    db: DbSession, actor: LangEdit, body: LanguageDefaultUpdate
) -> LanguageRead:
    return await service.set_default(db, actor, body)


@router.get(
    "/{code}/messages",
    response_model=LocaleMessages,
    responses={304: {"description": "Not modified (ETag)"}},
    summary="Translation overrides of an enabled language (public, nested messages)",
)
async def locale_messages(
    db: DbSession,
    code: str,
    response: Response,
    if_none_match: Annotated[str | None, Header()] = None,
) -> LocaleMessages | Response:
    _, version = await service.overrides_version(db, code)
    etag = f'"{version}"'
    if if_none_match and etag in {tag.strip() for tag in if_none_match.split(",")}:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={"ETag": etag, "Cache-Control": PUBLIC_CACHE},
        )
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return await service.locale_messages(db, code)


@router.get("", response_model=Page[LanguageRead], summary="Languages")
async def list_languages(
    db: DbSession,
    _: LangView,
    params: Params,
    is_enabled: Annotated[bool | None, Query()] = None,
) -> Page[LanguageRead]:
    return await service.list_languages(db, params, is_enabled=is_enabled)


@router.post(
    "",
    response_model=LanguageRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a custom language (starts as English)",
)
async def create_language(db: DbSession, actor: LangAdd, body: LanguageCreate) -> LanguageRead:
    return await service.create_language(db, actor, body)


@router.get("/{language_id}", response_model=LanguageRead, summary="A language")
async def get_language(db: DbSession, _: LangView, language_id: int) -> LanguageRead:
    return await service.get_language(db, language_id)


@router.patch(
    "/{language_id}",
    response_model=LanguageRead,
    summary="Edit a language (name, RTL, offered in switchers)",
)
async def update_language(
    db: DbSession, actor: LangEdit, language_id: int, body: LanguageUpdate
) -> LanguageRead:
    return await service.update_language(db, actor, language_id, body)


@router.delete(
    "/{language_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a custom language without translations",
)
async def delete_language(db: DbSession, actor: LangDelete, language_id: int) -> None:
    await service.delete_language(db, actor, language_id)


@router.get(
    "/{language_id}/overrides",
    response_model=Page[TranslationOverrideRead],
    summary="Translation overrides of a language",
)
async def list_overrides(
    db: DbSession,
    _: LangView,
    language_id: int,
    params: Params,
    namespace: Annotated[str | None, Query(max_length=64)] = None,
) -> Page[TranslationOverrideRead]:
    return await service.list_overrides(db, language_id, params, namespace=namespace)


@router.put(
    "/{language_id}/overrides",
    response_model=TranslationOverrideRead,
    summary="Create or update one translation",
)
async def upsert_override(
    db: DbSession, actor: LangEdit, language_id: int, body: TranslationOverrideUpsert
) -> TranslationOverrideRead:
    return await service.upsert_override(db, actor, language_id, body)


@router.delete(
    "/{language_id}/overrides",
    response_model=MessageResponse,
    summary="Remove every translation override of a language",
)
async def clear_overrides(db: DbSession, actor: LangDelete, language_id: int) -> MessageResponse:
    count = await service.clear_overrides(db, actor, language_id)
    return MessageResponse(message=f"{count} translations removed")


@router.delete(
    "/{language_id}/overrides/{override_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revert one translation to the bundled text",
)
async def delete_override(
    db: DbSession, actor: LangEdit, language_id: int, override_id: int
) -> None:
    await service.delete_override(db, actor, language_id, override_id)
