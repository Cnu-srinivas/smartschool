"""School settings, module toggles and the two academic years (previous + current)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.permissions import module_keys, portal_feature_keys
from app.modules.academic_years import service as years_service
from app.modules.academic_years.models import AcademicYear
from app.modules.academic_years.schemas import AcademicYearCreate
from app.modules.attendance import service as attendance_service
from app.modules.attendance.schemas import AttendanceSettingsUpdate
from app.modules.hr import common as hr_common
from app.modules.hr.schemas import HrSettingsUpdate
from app.modules.settings import service as settings_service
from app.modules.settings.models import AttendanceMode, CurrencyPosition
from app.modules.settings.schemas import ModuleSettingsUpdate, SchoolSettingsUpdate
from app.seeds.defaults import academic_year_for
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core._common import EMAIL_DOMAIN, SCHOOL_NAME, WEEKEND, superadmin_actor


async def _year(
    db: AsyncSession, actor: CurrentUser, name: str, start: date, end: date
) -> AcademicYear:
    year = await db.scalar(select(AcademicYear).where(AcademicYear.name == name))
    if year is None:
        read = await years_service.create_year(
            db, actor, AcademicYearCreate(name=name, start_date=start, end_date=end)
        )
        year = await db.get(AcademicYear, read.id)
    assert year is not None  # noqa: S101
    return year


async def seed_school(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    settings_row = await settings_service.read_settings(db)
    start_month = settings_row.start_month or 4
    cur_name, cur_start, cur_end = academic_year_for(ctx.today, start_month)
    prev_name, prev_start, prev_end = academic_year_for(cur_start - timedelta(days=1), start_month)
    previous = await _year(db, actor, prev_name, prev_start, prev_end)
    current = await _year(db, actor, cur_name, cur_start, cur_end)
    await years_service.set_current(db, actor, current.id)
    ctx.academic_year_id = current.id
    ctx.previous_academic_year_id = previous.id

    await settings_service.update_settings(
        db,
        actor,
        SchoolSettingsUpdate(
            name=SCHOOL_NAME,
            code="GVPS",
            address="12 Lake View Road, Greenfield, Karnataka 560042, India",
            phone="+91 80 4123 5678",
            email=f"office@{EMAIL_DOMAIN}",
            website="https://www.greenvalley.example",
            currency_code="INR",
            currency_symbol="₹",
            currency_position=CurrencyPosition.BEFORE,
            timezone="Asia/Kolkata",
            date_format="DD-MM-YYYY",
            locale="en",
            start_month=start_month,
            week_start_day=0,
            attendance_mode=AttendanceMode.DAILY,
            student_panel_login=True,
            parent_panel_login=True,
            maintenance_mode=False,
        ),
    )
    await settings_service.update_modules(
        db,
        actor,
        ModuleSettingsUpdate(
            modules=dict.fromkeys(module_keys(), True),
            student_portal=dict.fromkeys(portal_feature_keys(), True),
            parent_portal=dict.fromkeys(portal_feature_keys(), True),
        ),
    )
    await attendance_service.update_settings(
        db,
        actor,
        AttendanceSettingsUpdate(
            edit_window_days=7, weekly_off_days=list(WEEKEND), auto_absent_enabled=False
        ),
    )
    await hr_common.update_hr_settings(
        db, actor, HrSettingsUpdate(weekend_days=list(WEEKEND), employee_id_prefix="GV")
    )
    ctx.refs["year.current.name"] = current.name
    ctx.refs["year.previous.name"] = previous.name
    return {"academic_years": 2, "modules_enabled": len(module_keys())}
