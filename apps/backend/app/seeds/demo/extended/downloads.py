"""Download center: content types, uploaded files and links, shares to every audience kind
(one expired, one with a public link), and video tutorials."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.downloads import service as svc
from app.modules.downloads import videos
from app.modules.downloads.models import DownloadAudienceKind
from app.modules.downloads.schemas import (
    AudienceInput,
    ContentCreate,
    ContentTypeCreate,
    PublicLinkCreate,
    ShareCreate,
    VideoCreate,
)
from app.modules.roles.models import Role
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import (
    admin_actor,
    pdf_bytes,
    png_bytes,
    storage,
    text_bytes,
    upload,
)
from app.seeds.demo.extended._people import demo_student_id

TYPES = [
    ("Assignments", "Worksheets and take-home assignments"),
    ("Study material", "Notes, summaries and reference material"),
    ("Syllabus", "Syllabus and exam blueprints"),
    ("Circulars", "School circulars and forms"),
    ("Other downloads", None),
]
# (title, type index, filename, kind)
FILES = [
    ("Class 9 Mathematics syllabus", 2, "class9-maths-syllabus.pdf", "pdf"),
    ("Class 5 English worksheet - nouns", 0, "class5-english-worksheet.pdf", "pdf"),
    ("Science formula sheet", 1, "science-formula-sheet.txt", "txt"),
    ("Annual sports day circular", 3, "sports-day-circular.pdf", "pdf"),
    ("Holiday homework list", 0, "holiday-homework.txt", "txt"),
    ("School map", 4, "school-map.png", "png"),
    ("Staff duty roster", 3, "staff-duty-roster.csv", "csv"),
    ("Mid-term exam timetable", 2, "midterm-timetable.pdf", "pdf"),
]
VIDEOS = [
    (
        "Fractions made easy",
        "https://www.youtube.com/watch?v=n0FZhQ_GkKw",
        [("Class 5", "A"), ("Class 5", "B")],
    ),
    (
        "Photosynthesis explained",
        "https://youtu.be/D1Ymc311XS8",
        [("Class 5", "A"), ("Class 9", "A")],
    ),
    ("Newton's laws of motion", "https://vimeo.com/76979871", [("Class 9", "A"), ("Class 9", "B")]),
    (
        "Quadratic equations",
        "https://www.youtube.com/watch?v=IlNAJl36-10",
        [("Class 9", "A"), ("Class 10", "A")],
    ),
    (
        "English grammar - tenses",
        "https://vimeo.com/148751763",
        [("Class 5", "A"), ("Class 9", "A")],
    ),
]


def _payload(name: str, kind: str, title: str) -> tuple[bytes, str]:
    if kind == "pdf":
        return pdf_bytes(title, ["Green Valley Public School", "Demo download"]), "application/pdf"
    if kind == "png":
        return png_bytes(16, 16, (30, 120, 80)), "image/png"
    if kind == "csv":
        return text_bytes(
            "day,staff,duty", "Monday,Mr. Thomas,Gate", "Tuesday,Ms. Nisha,Library"
        ), "text/csv"
    return text_bytes(title, "", "1. Read chapter 3", "2. Practise the examples"), "text/plain"


async def seed_downloads(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    store = storage(ctx)
    types = [
        await svc.create_type(db, actor, ContentTypeCreate(name=n, description=d)) for n, d in TYPES
    ]
    contents = []
    for title, type_idx, filename, kind in FILES:
        data, mime = _payload(filename, kind, title)
        uploaded = await svc.upload(db, store, actor, upload(filename, data, mime))
        contents.append(
            await svc.create_content(
                db,
                actor,
                ContentCreate(
                    title=title,
                    content_type_id=types[type_idx].id,
                    description=f"{title} ({kind.upper()})",
                    file_id=uploaded.file_id,
                ),
            )
        )
    contents.append(
        await svc.create_content(
            db,
            actor,
            ContentCreate(
                title="NCERT e-textbooks",
                content_type_id=types[1].id,
                external_url="https://ncert.nic.in/textbook.php",
            ),
        )
    )
    c = [x.id for x in contents]
    today = ctx.today
    teacher_role = await db.scalar(select(Role.id).where(Role.name == "Teacher"))
    cs5 = ctx.class_section_ids.get(("Class 5", "A"))
    cs9 = ctx.class_section_ids.get(("Class 9", "A"))
    demo_sid = demo_student_id(ctx)

    shares: list[tuple[str, list[int], list[AudienceInput], int, int | None]] = [
        (
            "Sports day circular",
            [c[3]],
            [
                AudienceInput(kind=DownloadAudienceKind.ALL_STUDENTS),
                AudienceInput(kind=DownloadAudienceKind.ALL_PARENTS),
            ],
            -5,
            25,
        ),
        (
            "Holiday homework",
            [c[4], c[8]],
            [AudienceInput(kind=DownloadAudienceKind.ALL_STUDENTS)],
            -2,
            None,
        ),
        (
            "Mid-term timetable (expired)",
            [c[7]],
            [AudienceInput(kind=DownloadAudienceKind.ALL_STUDENTS)],
            -60,
            -30,
        ),
    ]
    if cs9:
        shares.append(
            (
                "Class 9-A maths syllabus",
                [c[0], c[2]],
                [AudienceInput(kind=DownloadAudienceKind.CLASS_SECTION, class_section_id=cs9)],
                -10,
                None,
            )
        )
    if cs5:
        shares.append(
            (
                "Class 5-A English worksheet",
                [c[1]],
                [AudienceInput(kind=DownloadAudienceKind.CLASS_SECTION, class_section_id=cs5)],
                -3,
                14,
            )
        )
    if demo_sid:
        shares.append(
            (
                "Extra practice for you",
                [c[2], c[5]],
                [AudienceInput(kind=DownloadAudienceKind.STUDENT, student_id=demo_sid)],
                -1,
                None,
            )
        )
    if teacher_role:
        shares.append(
            (
                "Staff duty roster",
                [c[6]],
                [AudienceInput(kind=DownloadAudienceKind.ROLE, role_id=teacher_role)],
                -4,
                None,
            )
        )
    created = []
    for title, content_ids, audiences, start, until in shares:
        created.append(
            await svc.create_share(
                db,
                actor,
                ShareCreate(
                    title=title,
                    description=f"<p>{title}</p>",
                    share_date=today + timedelta(days=start),
                    valid_until=today + timedelta(days=until) if until is not None else None,
                    content_ids=content_ids,
                    audiences=audiences,
                ),
            )
        )
    # A public link on the sports-day circular. The token is shown once and is random per run,
    # so it is only kept in the run context (``downloads.public_link_url``), never in docs.
    link = await svc.create_public_link(
        db,
        actor,
        created[0].id,
        PublicLinkCreate(expires_at=datetime.now(UTC) + timedelta(days=14)),
    )
    ctx.refs["downloads.public_link_url"] = link.url

    made_videos = 0
    for title, url, sections in VIDEOS:
        ids = [ctx.class_section_ids[s] for s in sections if s in ctx.class_section_ids]
        if not ids:
            continue
        await videos.create_video(
            db,
            actor,
            VideoCreate(
                title=title, video_url=url, description=f"<p>{title}</p>", class_section_ids=ids
            ),
        )
        made_videos += 1
    await db.commit()
    return {
        "content_types": len(types),
        "contents": len(contents),
        "shares": len(created),
        "expired_shares": 1,
        "public_links": 1,
        "videos": made_videos,
    }
