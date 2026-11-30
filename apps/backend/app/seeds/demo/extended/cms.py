"""Front CMS: public site on, settings, header/footer menus, pages, news (published,
scheduled, expired), events, gallery albums with generated PNGs, banners, contact messages.

Contact messages are written as ``CmsContactMessage`` rows plus the same audit entry the
public form records: the public endpoint is rate-limited per IP through Redis and e-mails the
school, neither of which a seeder should do.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.modules.cms import (
    content_service,
    gallery_service,
    media_service,
    menus_service,
    site_service,
)
from app.modules.cms.models import (
    CmsContactMessage,
    CmsContactStatus,
    CmsLinkType,
    CmsMediaKind,
    CmsMenuLocation,
    CmsPage,
    CmsPublishStatus,
    CmsSystemPage,
)
from app.modules.cms.schemas import (
    CmsAlbumCreate,
    CmsAlbumImagesAdd,
    CmsAlbumImageUpdate,
    CmsBannerCreate,
    CmsContactMessageUpdate,
    CmsEventCreate,
    CmsHomeSections,
    CmsMenuItemCreate,
    CmsNewsCreate,
    CmsPageCreate,
    CmsPageUpdate,
    CmsSettingsUpdate,
)
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ModuleSettingsUpdate
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor, png_bytes, storage, upload

PUBLISHED = CmsPublishStatus.PUBLISHED
COLOURS = [(22, 101, 52), (30, 64, 175), (180, 83, 9), (126, 34, 206), (190, 18, 60), (8, 145, 178)]


async def seed_cms(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    store = storage(ctx)
    now = datetime.now(UTC).replace(microsecond=0)
    site = get_settings().frontend_url.rstrip("/")
    if not await settings_service.is_module_enabled(db, site_service.MODULE_KEY):
        await settings_service.update_modules(
            db, actor, ModuleSettingsUpdate(modules={site_service.MODULE_KEY: True})
        )

    # --- Media (generated PNGs) ---------------------------------------------------------------
    media = []
    for i, rgb in enumerate(COLOURS * 2):
        read = await media_service.upload_media(
            db,
            store,
            actor,
            upload(f"photo-{i + 1}.png", png_bytes(32, 20, rgb), "image/png"),
            CmsMediaKind.IMAGE,
            f"Campus photo {i + 1}",
        )
        media.append(read.id)

    await site_service.update_settings(
        db,
        actor,
        CmsSettingsUpdate(
            is_enabled=True,
            primary_color="#166534",
            accent_color="#f59e0b",
            favicon_media_id=media[0],
            contact_email="office@greenvalley.example",
            contact_phone="+91 80 4000 1234",
            contact_address="12 Lake View Road, Greenfield, Karnataka 560010",
            footer_text="Green Valley Public School - Learning for life since 1998.",
            seo_description="Green Valley Public School, Greenfield: CBSE, Class 1 to 10.",
            show_apply_link=True,
            social_links={
                "facebook": "https://www.facebook.com/greenvalley.example",
                "instagram": "https://www.instagram.com/greenvalley.example",
                "youtube": "https://www.youtube.com/@greenvalley.example",
            },
            home_sections=CmsHomeSections(),
        ),
    )

    # --- Pages: system pages (home, contact) get real content, plus About / Admissions ---------
    await content_service.ensure_system_pages(db)
    system = {
        p.system_key: p.id
        for p in (await db.scalars(select(CmsPage).where(CmsPage.system_key.is_not(None)))).all()
    }
    if CmsSystemPage.HOME in system:
        await content_service.update_page(
            db,
            actor,
            system[CmsSystemPage.HOME],
            CmsPageUpdate(
                body_html="<h2>Welcome to Green Valley Public School</h2>"
                "<p>A caring, modern school "
                "where every child learns to think, create and lead.</p>",
                seo_title="Green Valley Public School - Home",
                featured_media_id=media[1],
            ),
        )
    if CmsSystemPage.CONTACT in system:
        await content_service.update_page(
            db,
            actor,
            system[CmsSystemPage.CONTACT],
            CmsPageUpdate(body_html="<p>Office hours: Monday to Saturday, 8 am - 3 pm.</p>"),
        )
    pages = {}
    for title, body, status in (
        (
            "About us",
            "<p>Founded in 1998, we serve 600 students with 40 dedicated teachers.</p>"
            "<h3>Our vision</h3><p>Every child confident, curious and kind.</p>",
            PUBLISHED,
        ),
        (
            "Admissions",
            "<p>Admissions for 2027-28 open on 1 December. Apply online or visit the "
            "office.</p><ul><li>Class 1: age 6 by 31 March</li><li>Transfer students "
            "need a TC</li></ul>",
            PUBLISHED,
        ),
        (
            "Facilities",
            "<p>Science labs, library with 3,000 books, smart classrooms, transport "
            "and hostels.</p>",
            PUBLISHED,
        ),
        (
            "Fee structure 2027-28 (draft)",
            "<p>Being finalised by the management.</p>",
            CmsPublishStatus.DRAFT,
        ),
    ):
        read = await content_service.create_page(
            db,
            actor,
            CmsPageCreate(title=title, body_html=body, status=status, seo_description=title),
        )
        pages[title] = read.id

    # --- News: published, scheduled for the future, expired ---------------------------------
    news = [
        ("Students win the inter-school science fair", -3, None, PUBLISHED),
        ("Annual sports day on 12 December", -1, None, PUBLISHED),
        ("New smart classrooms inaugurated", -20, None, PUBLISHED),
        ("Winter vacation schedule announced", 5, None, PUBLISHED),  # scheduled
        ("Summer camp registrations (closed)", -90, -30, PUBLISHED),  # expired
        ("Draft: PTA meeting minutes", -2, None, CmsPublishStatus.DRAFT),
    ]
    for i, (title, publish, expires, status) in enumerate(news):
        await content_service.create_news(
            db,
            actor,
            CmsNewsCreate(
                title=title,
                summary=title + ".",
                body_html=f"<p>{title}. More details are available from the school office.</p>",
                image_media_id=media[2 + i % 6],
                status=status,
                publish_at=now + timedelta(days=publish),
                expires_at=now + timedelta(days=expires) if expires is not None else None,
            ),
        )

    # --- Events -------------------------------------------------------------------------------
    events = [
        ("Annual day celebrations", 30, 30, "School auditorium"),
        ("Parent orientation for Class 1", 12, 12, "Seminar hall"),
        ("Science exhibition", -25, -24, "Science block"),
        ("Inter-house football tournament", 3, 6, "Sports ground"),
    ]
    for i, (title, start, end, venue) in enumerate(events):
        await content_service.create_event(
            db,
            actor,
            CmsEventCreate(
                title=title,
                summary=f"{title} at the {venue.lower()}.",
                body_html=f"<p>Join us for the {title.lower()}.</p>",
                venue=venue,
                start_date=ctx.today + timedelta(days=start),
                end_date=ctx.today + timedelta(days=end),
                image_media_id=media[i],
                status=PUBLISHED,
                publish_at=now - timedelta(days=40),
            ),
        )

    # --- Gallery ------------------------------------------------------------------------------
    albums = 0
    for title, ids, status in (
        ("Sports day 2025", media[0:5], PUBLISHED),
        ("Science fair", media[5:9], PUBLISHED),
        ("Annual day rehearsals (draft)", media[9:11], CmsPublishStatus.DRAFT),
    ):
        album = await gallery_service.create_album(
            db,
            actor,
            CmsAlbumCreate(
                title=title,
                description=f"Photos: {title}",
                cover_media_id=ids[0],
                status=status,
                publish_at=now - timedelta(days=10),
            ),
        )
        read = await gallery_service.add_album_images(
            db, actor, album.id, CmsAlbumImagesAdd(media_ids=ids)
        )
        if read.images:
            await gallery_service.update_album_image(
                db,
                actor,
                album.id,
                read.images[0].id,
                CmsAlbumImageUpdate(caption="Opening ceremony"),
            )
        albums += 1

    # --- Banners: two live, one expired, one scheduled -----------------------------------------
    banners = [
        ("Admissions open for 2027-28", media[6], f"{site}/admissions", "Apply now", None, None),
        ("Congratulations to our science fair winners", media[7], None, None, -5, 20),
        ("Summer camp 2026", media[8], None, None, -120, -60),
        ("Annual day - save the date", media[9], None, None, 10, 35),
    ]
    for title, media_id, link, label, start, end in banners:
        await gallery_service.create_banner(
            db,
            actor,
            CmsBannerCreate(
                title=title,
                caption=title,
                media_id=media_id,
                link_url=link,
                link_label=label,
                starts_on=ctx.today + timedelta(days=start) if start is not None else None,
                ends_on=ctx.today + timedelta(days=end) if end is not None else None,
            ),
        )

    # --- Menus --------------------------------------------------------------------------------
    header = [
        ("Home", CmsLinkType.PAGE, system.get(CmsSystemPage.HOME), None),
        ("About us", CmsLinkType.PAGE, pages["About us"], None),
        ("Admissions", CmsLinkType.PAGE, pages["Admissions"], None),
        ("News", CmsLinkType.NEWS, None, None),
        ("Events", CmsLinkType.EVENTS, None, None),
        ("Gallery", CmsLinkType.GALLERY, None, None),
        ("Contact", CmsLinkType.PAGE, system.get(CmsSystemPage.CONTACT), None),
    ]
    items = 0
    about_item = None
    for label, kind, page_id, url in header:
        if kind is CmsLinkType.PAGE and page_id is None:
            continue
        menu = await menus_service.create_item(
            db,
            actor,
            CmsMenuLocation.HEADER,
            CmsMenuItemCreate(label=label, link_type=kind, page_id=page_id, url=url),
        )
        items += 1
        if label == "About us":
            about_item = next(i.id for i in menu.items if i.label == "About us")
    if about_item is not None:
        await menus_service.create_item(
            db,
            actor,
            CmsMenuLocation.HEADER,
            CmsMenuItemCreate(
                label="Facilities",
                link_type=CmsLinkType.PAGE,
                page_id=pages["Facilities"],
                parent_id=about_item,
            ),
        )
        items += 1
    for label, kind, page_id, url, new_tab in (
        ("Admissions", CmsLinkType.PAGE, pages["Admissions"], None, False),
        ("Contact us", CmsLinkType.PAGE, system.get(CmsSystemPage.CONTACT), None, False),
        ("Student / parent login", CmsLinkType.URL, None, f"{site}/login", False),
        ("CBSE", CmsLinkType.URL, None, "https://www.cbse.gov.in", True),
    ):
        if kind is CmsLinkType.PAGE and page_id is None:
            continue
        await menus_service.create_item(
            db,
            actor,
            CmsMenuLocation.FOOTER,
            CmsMenuItemCreate(
                label=label, link_type=kind, page_id=page_id, url=url, open_in_new_tab=new_tab
            ),
        )
        items += 1

    # --- Contact messages ---------------------------------------------------------------------
    messages = [
        (
            "Rekha Nair",
            "rekha.nair@mail.example",
            "Admission for Class 3",
            "Is there a seat in Class 3 for 2027?",
        ),
        (
            "Arun Prakash",
            "arun.p@mail.example",
            "Bus route",
            "Does the school bus cover Whitefield?",
        ),
        ("Fatima Sheikh", "fatima.s@mail.example", "Alumni meet", "When is the next alumni meet?"),
    ]
    for i, (name, email, subject, body) in enumerate(messages):
        row = CmsContactMessage(
            name=name,
            email=email,
            phone=None,
            subject=subject,
            message=body,
            ip_address="203.0.113.50",
        )
        db.add(row)
        await db.flush()
        await audit.record(db, None, "submit", "cms_contact_message", row.id, {"subject": subject})
        if i == 2:
            await db.commit()
            await site_service.update_message(
                db, actor, row.id, CmsContactMessageUpdate(status=CmsContactStatus.READ)
            )
    await db.commit()
    return {
        "media": len(media),
        "pages": len(pages) + len(system),
        "news": len(news),
        "events": len(events),
        "albums": albums,
        "banners": len(banners),
        "menu_items": items,
        "contact_messages": len(messages),
    }
