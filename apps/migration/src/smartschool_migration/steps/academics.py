"""Step ``academics``: classes, sections, class-sections, subjects and subject groups."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.common import dedupe, existing_by_lower, lower_key, map_aliases

STEP = "academics"
PLAN = [
    ("classes", "classes", "name unique (case-insensitive); duplicates merged"),
    ("sections", "sections", "name unique; duplicates merged"),
    ("class_sections", "class_sections", "(class, section) unique"),
    ("subjects", "subjects", "name/code unique; duplicate codes dropped"),
    ("subject_groups", "subject_groups", "per academic year"),
    ("subject_group_subjects", "subject_group_subjects", ""),
    ("subject_group_class_sections", "subject_group_class_sections", "one group per cs/year"),
]


async def run(ctx: Context) -> None:
    from app.modules.core_academics.models import SchoolClass, Section

    await _named(ctx, "class", "classes", "class", SchoolClass, with_order=True)
    await _named(ctx, "section", "sections", "section", Section)
    await _class_sections(ctx)
    await _subjects(ctx)
    await _subject_groups(ctx)
    await ctx.commit()


async def _named(
    ctx: Context, entity: str, table: str, column: str, model: Any, with_order: bool = False
) -> None:
    items = []
    for order, row in enumerate(ctx.legacy.all(table)):
        name = cv.text(row.get(column), 50)
        if not name:
            ctx.skip(entity, table, row["id"], "missing_name", "Empty name")
            continue
        values: dict[str, Any] = {"name": name, "is_active": cv.yes(row.get("is_active", "yes"))}
        if with_order:
            values["sort_order"] = order
        items.append((row["id"], values))
    unique, aliases = dedupe(ctx, entity, table, items, lower_key("name"), "name")
    existing = await existing_by_lower(ctx, model)
    await ctx.upsert(entity, model, unique, adopt=existing, adopt_key=lower_key("name"))
    await map_aliases(ctx, entity, aliases)


async def ensure_class_section(ctx: Context, legacy_class: Any, legacy_section: Any) -> int | None:
    """New ``class_sections.id`` for a legacy (class_id, section_id) pair, created on demand
    (legacy enrolments may use pairs that were later removed from ``class_sections``)."""
    from app.modules.core_academics.models import ClassSection

    key = f"{legacy_class}:{legacy_section}"
    found = await ctx.idmap.get("class_section_pair", key)
    if found:
        return found
    class_id = await ctx.idmap.get("class", legacy_class)
    section_id = await ctx.idmap.get("section", legacy_section)
    if class_id is None or section_id is None:
        return None
    new_id = await ctx.session.scalar(
        select(ClassSection.id).where(
            ClassSection.class_id == class_id, ClassSection.section_id == section_id
        )
    )
    if new_id is None:
        obj = ClassSection(class_id=class_id, section_id=section_id, is_active=True)
        ctx.session.add(obj)
        await ctx.session.flush()
        new_id = obj.id
        ctx.count("class_section", "inserted")
    await ctx.idmap.put("class_section_pair", key, int(new_id))
    return int(new_id)


async def _class_sections(ctx: Context) -> None:
    mapped = []
    for row in ctx.legacy.all("class_sections"):
        cs = await ensure_class_section(ctx, row.get("class_id"), row.get("section_id"))
        if cs is None:
            ctx.skip(
                "class_section",
                "class_sections",
                row["id"],
                "missing_parent",
                "Class or section not migrated",
            )
            continue
        mapped.append((row["id"], cs))
    await ctx.idmap.put_many("class_section", mapped)


async def _subjects(ctx: Context) -> None:
    from app.modules.core_academics.models import Subject

    items = []
    codes: set[str] = set()
    for row in ctx.legacy.all("subjects"):
        name = cv.text(row.get("name"), 100)
        if not name:
            ctx.skip("subject", "subjects", row["id"], "missing_name", "Empty subject name")
            continue
        code = cv.text(row.get("code"))
        if code and len(code) > 30:
            ctx.warn("subject", "subjects", row["id"], "truncated", "Code cut to 30 characters")
            code = code[:30]
        if code and code.lower() in codes:
            ctx.warn("subject", "subjects", row["id"], "duplicate_code", "Duplicate code dropped")
            code = None
        if code:
            codes.add(code.lower())
        kind = "practical" if (cv.text(row.get("type")) or "").lower() == "practical" else "theory"
        items.append(
            (
                row["id"],
                {
                    "name": name,
                    "code": code,
                    "type": kind,
                    "is_active": cv.yes(row.get("is_active", "yes")),
                },
            )
        )
    unique, aliases = dedupe(ctx, "subject", "subjects", items, lower_key("name"), "subject name")
    existing = await existing_by_lower(ctx, Subject)
    # A pre-existing target subject may already hold one of the codes: drop ours then.
    taken_codes = await existing_by_lower(ctx, Subject, "code")
    for _, values in unique:
        code = values.get("code")
        key = values["name"].lower()
        if code and code.lower() in taken_codes and taken_codes[code.lower()] != existing.get(key):
            values["code"] = None
    await ctx.upsert("subject", Subject, unique, adopt=existing, adopt_key=lower_key("name"))
    await map_aliases(ctx, "subject", aliases)


async def _subject_groups(ctx: Context) -> None:
    from app.modules.academics.models import (
        SubjectGroup,
        SubjectGroupClassSection,
        SubjectGroupSubject,
    )

    items = []
    for row in ctx.legacy.all("subject_groups"):
        year = await ctx.idmap.get("academic_year", row.get("session_id"))
        name = cv.text(row.get("name"), 100)
        if year is None or not name:
            ctx.skip(
                "subject_group",
                "subject_groups",
                row["id"],
                "missing_parent",
                "Session not migrated or empty name",
            )
            continue
        items.append(
            (
                row["id"],
                {
                    "name": name,
                    "description": cv.text(row.get("description")),
                    "academic_year_id": year,
                },
            )
        )
    unique, aliases = dedupe(
        ctx,
        "subject_group",
        "subject_groups",
        items,
        lambda v: f"{v['academic_year_id']}:{v['name'].lower()}",
        "group name in the session",
    )
    live = await ctx.session.execute(
        select(SubjectGroup.academic_year_id, SubjectGroup.name, SubjectGroup.id).where(
            SubjectGroup.deleted_at.is_(None)
        )
    )
    existing = {f"{y}:{n.lower()}": int(i) for y, n, i in live}
    await ctx.upsert(
        "subject_group",
        SubjectGroup,
        unique,
        adopt=existing,
        adopt_key=lambda v: f"{v['academic_year_id']}:{v['name'].lower()}",
    )
    await map_aliases(ctx, "subject_group", aliases)

    # Group <-> subject (natural key (group, subject)).
    links = []
    seen: set[tuple[int, int]] = set()
    for row in ctx.legacy.all("subject_group_subjects"):
        group = await ctx.idmap.get("subject_group", row.get("subject_group_id"))
        subject = await ctx.idmap.get("subject", row.get("subject_id"))
        if group is None or subject is None:
            ctx.skip(
                "subject_group_subject",
                "subject_group_subjects",
                row["id"],
                "missing_parent",
                "Group or subject not migrated",
            )
            continue
        if (group, subject) in seen:
            continue
        seen.add((group, subject))
        links.append((row["id"], {"subject_group_id": group, "subject_id": subject}))
    have = {
        (g, s): int(i)
        for g, s, i in await ctx.session.execute(
            select(
                SubjectGroupSubject.subject_group_id,
                SubjectGroupSubject.subject_id,
                SubjectGroupSubject.id,
            )
        )
    }
    await ctx.upsert(
        "subject_group_subject",
        SubjectGroupSubject,
        links,
        adopt={f"{g}:{s}": i for (g, s), i in have.items()},
        adopt_key=lambda v: f"{v['subject_group_id']}:{v['subject_id']}",
    )

    # Group <-> class-section, one group per (class-section, year).
    cs_links = []
    taken: set[tuple[int, int]] = set()
    for row in ctx.legacy.all("subject_group_class_sections"):
        group = await ctx.idmap.get("subject_group", row.get("subject_group_id"))
        cs = await ctx.idmap.get("class_section", row.get("class_section_id"))
        year = await ctx.idmap.get("academic_year", row.get("session_id"))
        if group is None or cs is None or year is None:
            ctx.skip(
                "subject_group_class_section",
                "subject_group_class_sections",
                row["id"],
                "missing_parent",
                "Group, class-section or session not migrated",
            )
            continue
        if (cs, year) in taken:
            ctx.skip(
                "subject_group_class_section",
                "subject_group_class_sections",
                row["id"],
                "second_group",
                "Class-section already has a subject group in this year",
            )
            continue
        taken.add((cs, year))
        cs_links.append(
            (
                row["id"],
                {"subject_group_id": group, "class_section_id": cs, "academic_year_id": year},
            )
        )
    have_cs = {
        f"{c}:{y}": int(i)
        for c, y, i in await ctx.session.execute(
            select(
                SubjectGroupClassSection.class_section_id,
                SubjectGroupClassSection.academic_year_id,
                SubjectGroupClassSection.id,
            )
        )
    }
    await ctx.upsert(
        "subject_group_class_section",
        SubjectGroupClassSection,
        cs_links,
        adopt=have_cs,
        adopt_key=lambda v: f"{v['class_section_id']}:{v['academic_year_id']}",
    )
