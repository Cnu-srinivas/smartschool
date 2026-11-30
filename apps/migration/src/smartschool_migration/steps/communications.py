"""Step ``communications``: legacy saved email/SMS templates -> custom notification templates.

Legacy ``email_template`` / ``sms_template`` are free-text templates for composed messages,
the same role as the rewrite's custom templates (``event_key`` NULL). Legacy placeholders
(``{student_name}`` style) are kept verbatim: review them against the variables of the
composer. Event templates (``notification_setting``) are not migrated: the rewrite ships
its own defaults per event and uses different variables.
"""

from __future__ import annotations

from smartschool_migration import convert as cv
from smartschool_migration.context import Context

STEP = "communications"
PLAN = [
    ("email_template", "notification_templates (email, custom)", "placeholders kept verbatim"),
    ("sms_template", "notification_templates (sms, custom)", ""),
    ("notification_setting", "-", "NOT migrated (rewrite event defaults)"),
]


async def run(ctx: Context) -> None:
    from app.modules.communications.models import NotificationTemplate

    for channel, table, entity in (
        ("email", "email_template", "email_template"),
        ("sms", "sms_template", "sms_template"),
    ):
        items = []
        for row in ctx.legacy.all(table):
            title = cv.text(row.get("title"), 150)
            body = cv.text(row.get("message"))
            if not title or not body:
                ctx.skip(entity, table, row["id"], "invalid_row", "Empty title or message")
                continue
            items.append(
                (
                    row["id"],
                    {
                        "channel": channel,
                        "event_key": None,
                        "name": title,
                        "subject": cv.text(row.get("title"), 255) if channel == "email" else None,
                        "body": body,
                        "provider_template_id": None,
                    },
                )
            )
        await ctx.upsert(entity, NotificationTemplate, items)
    await ctx.commit()
