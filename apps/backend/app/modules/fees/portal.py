"""Student/parent portal reads. Every function checks ownership first (404 on mismatch)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_school_settings_row, resolve_academic_year
from app.core.errors import NotFound, PermissionDenied
from app.core.ownership import accessible_student_ids, ensure_student_access
from app.core.pagination import Page, PageParams
from app.modules.fees import billing, collection
from app.modules.fees import repository as repo
from app.modules.fees.models import OfflinePaymentSubmission, PaymentStatus
from app.modules.fees.schemas import OfflineSubmissionRead, PaymentRead, StudentFeeAccount
from app.modules.settings.service import effective_portal, is_module_enabled
from app.modules.users.models import UserType


async def ensure_fees_enabled(db: AsyncSession, current: CurrentUser) -> None:
    if not await is_module_enabled(db, "fees_collection"):
        raise PermissionDenied("Fees are not enabled", code="module_disabled")
    row = await get_school_settings_row(db)
    if row is None:
        return
    panel = "parent" if current.user_type is UserType.PARENT else "student"
    if not effective_portal(row, panel).get("fees", False):
        raise PermissionDenied("Fees are not enabled in the portal", code="feature_disabled")


async def check_student(db: AsyncSession, current: CurrentUser, student_id: int) -> None:
    await ensure_fees_enabled(db, current)
    await ensure_student_access(db, current, student_id)


async def account(db: AsyncSession, current: CurrentUser, student_id: int) -> StudentFeeAccount:
    await check_student(db, current, student_id)
    year = await resolve_academic_year(db, None)
    return await billing.student_account(db, student_id, year, None)


async def payments(
    db: AsyncSession, current: CurrentUser, student_id: int, params: PageParams
) -> Page[PaymentRead]:
    await check_student(db, current, student_id)
    return await collection.list_payments(
        db,
        params,
        date_from=None,
        date_to=None,
        method=None,
        source=None,
        status=PaymentStatus.COMPLETED,
        collector_id=None,
        student_id=student_id,
    )


async def payment_for_receipt(db: AsyncSession, current: CurrentUser, payment_id: int) -> int:
    await ensure_fees_enabled(db, current)
    payment = await repo.get_payment(db, payment_id)
    if payment is None or payment.student_id not in await accessible_student_ids(db, current):
        raise NotFound("Payment not found")
    return payment.id


async def offline_list(
    db: AsyncSession, current: CurrentUser, student_id: int, params: PageParams
) -> Page[OfflineSubmissionRead]:
    await check_student(db, current, student_id)
    return await collection.list_offline(db, params, None, [student_id])


async def offline_slip(
    db: AsyncSession, current: CurrentUser, submission_id: int
) -> OfflinePaymentSubmission:
    await ensure_fees_enabled(db, current)
    row = await db.get(OfflinePaymentSubmission, submission_id)
    if row is None or row.student_id not in await accessible_student_ids(db, current):
        raise NotFound("Offline payment not found")
    return row
