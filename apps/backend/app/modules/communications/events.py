"""Registry of notification events: key, allowed template variables, sample data, defaults.

Other modules trigger an event with ``notify(db, "<event_key>", recipients, context)``
(see ``app.modules.communications.notify``). ``context`` should supply the event's
variables; every template also gets the globals in ``GLOBAL_VARIABLES``.

Adding an event: append an ``EventDef`` here (one small edit in the communications module;
ask the platform owner) and give it default templates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class EventDef:
    key: str
    label: str
    description: str
    # variable name -> sample value (used for the live preview and template validation)
    variables: dict[str, Any]
    default_subject: str
    default_email_body: str
    default_sms_body: str
    default_channels: frozenset[str] = frozenset({"email"})
    # Which recipient kinds make sense for this event (UI hint + default flags).
    audiences: tuple[str, ...] = ("student", "guardian")


# Available in every template (filled by notify() / the preview).
GLOBAL_VARIABLES: dict[str, Any] = {
    "school_name": "Green Valley School",
    "recipient_name": "Alex Morgan",
}

_STUDENT = {
    "student_name": "Ann Lee",
    "admission_no": "ADM00042",
    "class_section": "Class 5 - A",
}

EVENTS: tuple[EventDef, ...] = (
    EventDef(
        key="student_admission",
        label="Student admission",
        description="A student was admitted.",
        variables={**_STUDENT, "admission_date": "2025-06-01", "academic_year": "2025-26"},
        default_subject="Welcome to {{ school_name }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>{{ student_name }} has been admitted to "
            "{{ class_section }} (admission no. {{ admission_no }}) for {{ academic_year }}."
            "</p>"
        ),
        default_sms_body=(
            "{{ student_name }} admitted to {{ class_section }}, adm. no {{ admission_no }}. "
            "{{ school_name }}"
        ),
    ),
    EventDef(
        key="login_credential",
        label="Login credentials",
        description="Account details with a link to set the password (no plain passwords).",
        variables={
            "username": "ann.lee",
            "set_password_url": "https://school.example/reset-password?token=...",
            "expires_hours": 72,
            "login_url": "https://school.example/login",
        },
        default_subject="Your {{ school_name }} account",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>Your username is <strong>{{ username }}"
            "</strong>. Set your password here (valid for {{ expires_hours }} hours): "
            '<a href="{{ set_password_url }}">{{ set_password_url }}</a></p>'
            '<p>Then sign in at <a href="{{ login_url }}">{{ login_url }}</a>.</p>'
        ),
        default_sms_body=(
            "{{ school_name }}: username {{ username }}. Set your password: {{ set_password_url }}"
        ),
        audiences=("student", "guardian", "staff"),
    ),
    EventDef(
        key="fee_due_reminder",
        label="Fee due reminder",
        description="Fees are due soon or overdue.",
        variables={
            **_STUDENT,
            "fee_name": "Term 1 tuition",
            "due_date": "2025-07-10",
            "amount_due": "1250.00",
            "currency": "USD",
        },
        default_subject="Fee reminder: {{ fee_name }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>{{ fee_name }} for {{ student_name }} "
            "({{ amount_due }} {{ currency }}) is due on {{ due_date }}.</p>"
        ),
        default_sms_body=(
            "Fee reminder: {{ fee_name }} for {{ student_name }}, {{ amount_due }} "
            "{{ currency }} due {{ due_date }}. {{ school_name }}"
        ),
        default_channels=frozenset({"email", "in_app"}),
    ),
    EventDef(
        key="fee_payment_received",
        label="Fee payment received",
        description="A fee payment was recorded.",
        variables={
            **_STUDENT,
            "amount": "500.00",
            "currency": "USD",
            "receipt_no": "RCPT-2025-0012",
            "paid_on": "2025-06-15",
        },
        default_subject="Payment received: {{ receipt_no }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>We received {{ amount }} {{ currency }} for "
            "{{ student_name }} on {{ paid_on }} (receipt {{ receipt_no }}). Thank you.</p>"
        ),
        default_sms_body=(
            "Received {{ amount }} {{ currency }} for {{ student_name }}, receipt "
            "{{ receipt_no }}. {{ school_name }}"
        ),
        default_channels=frozenset({"email", "in_app"}),
    ),
    EventDef(
        key="exam_result_published",
        label="Exam result published",
        description="Results of an exam were published.",
        variables={**_STUDENT, "exam_name": "Mid-term 2025", "result_url": "https://..."},
        default_subject="{{ exam_name }} results are available",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>The {{ exam_name }} results for "
            "{{ student_name }} are now available.</p>"
        ),
        default_sms_body="{{ exam_name }} results for {{ student_name }} are available.",
        default_channels=frozenset({"email", "in_app"}),
    ),
    EventDef(
        key="absent_student",
        label="Student absent",
        description="A student was marked absent.",
        variables={**_STUDENT, "date": "2025-06-12", "period": ""},
        default_subject="{{ student_name }} was absent on {{ date }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>{{ student_name }} ({{ class_section }}) "
            "was marked absent on {{ date }}{% if period %} ({{ period }}){% endif %}.</p>"
        ),
        default_sms_body="{{ student_name }} was absent on {{ date }}. {{ school_name }}",
        default_channels=frozenset({"sms"}),
        audiences=("guardian", "student"),
    ),
    EventDef(
        key="leave_status",
        label="Leave status changed",
        description="A leave request was approved or rejected.",
        variables={
            "applicant_name": "Ann Lee",
            "status": "approved",
            "from_date": "2025-06-20",
            "to_date": "2025-06-22",
            "remarks": "",
        },
        default_subject="Leave request {{ status }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>The leave request of {{ applicant_name }} "
            "from {{ from_date }} to {{ to_date }} was {{ status }}.</p>"
            "{% if remarks %}<p>{{ remarks }}</p>{% endif %}"
        ),
        default_sms_body=(
            "Leave {{ from_date }} to {{ to_date }} for {{ applicant_name }}: {{ status }}."
        ),
        default_channels=frozenset({"email", "in_app"}),
        audiences=("student", "guardian", "staff"),
    ),
    EventDef(
        key="password_reset",
        label="Password reset",
        description="A password reset link was requested.",
        variables={"username": "ann.lee", "reset_url": "https://...", "expires_minutes": 60},
        default_subject="Reset your {{ school_name }} password",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>Use this link to reset the password of "
            '{{ username }} (valid {{ expires_minutes }} minutes): <a href="{{ reset_url }}">'
            "{{ reset_url }}</a></p><p>If you did not ask for this, ignore this email.</p>"
        ),
        default_sms_body="Reset your password: {{ reset_url }}",
        audiences=("student", "guardian", "staff"),
    ),
    EventDef(
        key="homework_assigned",
        label="Homework assigned",
        description="New homework was assigned to a class.",
        variables={
            **_STUDENT,
            "subject": "Mathematics",
            "homework_date": "2025-06-10",
            "submission_date": "2025-06-14",
        },
        default_subject="New {{ subject }} homework",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>New {{ subject }} homework for "
            "{{ class_section }}, due {{ submission_date }}.</p>"
        ),
        default_sms_body="New {{ subject }} homework due {{ submission_date }}.",
        default_channels=frozenset({"in_app"}),
    ),
    EventDef(
        key="notice_published",
        label="Notice published",
        description="A notice was published on the notice board.",
        variables={"notice_title": "Sports day", "publish_date": "2025-06-01"},
        default_subject="New notice: {{ notice_title }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>A new notice was published: "
            "<strong>{{ notice_title }}</strong>.</p>"
        ),
        default_sms_body="New notice: {{ notice_title }}. {{ school_name }}",
        default_channels=frozenset({"in_app"}),
        audiences=("student", "guardian", "staff"),
    ),
    EventDef(
        key="birthday",
        label="Birthday wishes",
        description="Sent automatically every morning to students and staff born on that day.",
        variables={"first_name": "Ann"},
        default_subject="Happy birthday, {{ first_name }}!",
        default_email_body=(
            "<p>Dear {{ first_name }},</p><p>Everyone at {{ school_name }} wishes you a "
            "very happy birthday!</p>"
        ),
        default_sms_body="Happy birthday {{ first_name }}! Best wishes from {{ school_name }}.",
        default_channels=frozenset(),
        audiences=("student", "staff"),
    ),
    # Front CMS (phase 4): sent to the website's contact address; values are autoescaped.
    EventDef(
        key="cms_contact_message",
        label="Website contact message",
        description="Someone sent a message through the public website's contact form.",
        variables={
            "sender_name": "Jamie Doe",
            "sender_email": "jamie@example.com",
            "sender_phone": "+1 555 0100",
            "subject": "Admissions for next year",
            "message": "Hello, I would like to know more about admissions.",
            "received_at": "2025-06-01T09:30+00:00",
        },
        default_subject="Website message: {{ subject }}",
        default_email_body=(
            "<p>A message was sent through the {{ school_name }} website.</p>"
            "<p><strong>From:</strong> {{ sender_name }} ({{ sender_email }})"
            "{% if sender_phone %}, {{ sender_phone }}{% endif %}<br>"
            "<strong>Subject:</strong> {{ subject }}</p><pre>{{ message }}</pre>"
            "<p>Reply to the sender directly; the message is also listed in Front CMS "
            "settings.</p>"
        ),
        default_sms_body="Website message from {{ sender_name }}: {{ subject }}",
        audiences=("staff",),
    ),
    # Alumni (phase 4): sent to alumni contact addresses (raw-address recipients, so the
    # student/guardian/staff recipient toggles do not apply; the channel toggles do).
    EventDef(
        key="alumni_event",
        label="Alumni event",
        description="An alumni event was announced to former students.",
        variables={
            "event_title": "Alumni meet 2026",
            "event_date": "2026-12-20",
            "venue": "School auditorium",
        },
        default_subject="{{ event_title }} on {{ event_date }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>You are invited to "
            "<strong>{{ event_title }}</strong> on {{ event_date }}"
            "{% if venue %} at {{ venue }}{% endif %}.</p>"
        ),
        default_sms_body="{{ event_title }} on {{ event_date }}. {{ school_name }}",
        default_channels=frozenset({"email", "sms"}),
        audiences=(),
    ),
    # Library (phase 4): daily due-soon / overdue reminders per open loan.
    EventDef(
        key="library_due",
        label="Library book due",
        description="A borrowed library book is due soon or overdue.",
        variables={
            "member_name": "Ann Lee",
            "student_name": "Ann Lee",
            "book_title": "A Brief History of Time",
            "accession_no": "ACC-00123",
            "issued_on": "2025-06-01",
            "due_date": "2025-06-15",
            "days_overdue": 0,
            "fine_amount": "0.00",
            "currency": "USD",
            "reminder_kind": "due_soon",
        },
        default_subject=(
            "{% if days_overdue %}Overdue{% else %}Due soon{% endif %}: {{ book_title }}"
        ),
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>The library book <strong>{{ book_title }}"
            "</strong> ({{ accession_no }}) borrowed by {{ member_name }} on {{ issued_on }} "
            "{% if days_overdue %}was due on {{ due_date }} and is {{ days_overdue }} day(s) "
            "overdue. Fine so far: {{ fine_amount }} {{ currency }}.{% else %}is due on "
            "{{ due_date }}.{% endif %}</p>"
        ),
        default_sms_body=(
            "Library: {{ book_title }} {% if days_overdue %}overdue since {{ due_date }}, fine "
            "{{ fine_amount }} {{ currency }}{% else %}due {{ due_date }}{% endif %}."
        ),
        default_channels=frozenset({"email", "in_app"}),
        audiences=("student", "guardian", "staff"),
    ),
    # Transport (phase 4): a student was assigned a route / pickup point.
    EventDef(
        key="transport_assigned",
        label="Transport assigned",
        description="A student was assigned a transport route and pickup point.",
        variables={
            **_STUDENT,
            "route": "Route 3 - North",
            "pickup_point": "City Library",
            "pickup_time": "07:20",
            "drop_time": "15:40",
            "vehicle_no": "KA-01-AB-1234",
            "driver_name": "Ravi Kumar",
            "driver_phone": "+91 98765 43210",
            "start_date": "2025-06-01",
        },
        default_subject="Transport details for {{ student_name }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>From {{ start_date }}, {{ student_name }} "
            "({{ class_section }}) travels on <strong>{{ route }}</strong> from "
            "{{ pickup_point }}{% if pickup_time %} (pickup {{ pickup_time }}"
            "{% if drop_time %}, drop {{ drop_time }}{% endif %}){% endif %}.</p>"
            "{% if vehicle_no %}<p>Vehicle {{ vehicle_no }}{% if driver_name %}, driver "
            "{{ driver_name }}{% if driver_phone %} ({{ driver_phone }}){% endif %}"
            "{% endif %}.</p>{% endif %}"
        ),
        default_sms_body=(
            "{{ student_name }}: {{ route }}, stop {{ pickup_point }}"
            "{% if pickup_time %} at {{ pickup_time }}{% endif %} from {{ start_date }}."
        ),
        default_channels=frozenset({"in_app"}),
    ),
    # Hostel (phase 4): a student was allocated a hostel bed.
    EventDef(
        key="hostel_allocated",
        label="Hostel allocated",
        description="A student was allocated a hostel room.",
        variables={
            **_STUDENT,
            "hostel": "North Wing",
            "room_no": "204",
            "floor": "2",
            "start_date": "2025-06-01",
        },
        default_subject="Hostel room for {{ student_name }}",
        default_email_body=(
            "<p>Dear {{ recipient_name }},</p><p>From {{ start_date }}, {{ student_name }} "
            "({{ class_section }}) is allocated room <strong>{{ room_no }}</strong>"
            "{% if floor %} (floor {{ floor }}){% endif %} in {{ hostel }}.</p>"
        ),
        default_sms_body=(
            "{{ student_name }}: hostel {{ hostel }}, room {{ room_no }} from {{ start_date }}."
        ),
        default_channels=frozenset({"in_app"}),
    ),
)

EVENTS_BY_KEY: dict[str, EventDef] = {e.key: e for e in EVENTS}


def get_event(key: str) -> EventDef | None:
    return EVENTS_BY_KEY.get(key)


def sample_context(event: EventDef | None) -> dict[str, Any]:
    base = dict(GLOBAL_VARIABLES)
    if event is not None:
        base.update(event.variables)
    return base


def allowed_variables(event: EventDef | None) -> set[str]:
    return set(sample_context(event))
