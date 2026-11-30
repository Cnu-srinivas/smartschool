"""The permission catalog: the single source of truth for RBAC keys.

Derived from the legacy ``permission_group`` / ``permission_category`` seeds in
``application/controllers/install/database.sql``. Legacy short codes were renamed to clean
snake_case keys (typos fixed, plurals made singular, ambiguous names clarified); the
``legacy`` field of each resource records the original ``short_code`` for the data migration.

A permission is ``"<resource>:<action>"`` where action is one of view/add/edit/delete, and
only the actions listed for a resource exist. The catalog is seeded into the ``permissions``
table by ``python -m app.seeds``. **Only the foundation owner edits this file**; module agents
request new keys in their report.

Usage in a router::

    @router.get("", dependencies=[Depends(require_permission("student", "view"))])
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache


class Action(StrEnum):
    VIEW = "view"
    ADD = "add"
    EDIT = "edit"
    DELETE = "delete"


_ACTION_CODES = {"V": Action.VIEW, "A": Action.ADD, "E": Action.EDIT, "D": Action.DELETE}


@dataclass(frozen=True, slots=True)
class ResourceDef:
    key: str
    label: str
    actions: tuple[Action, ...]
    legacy: str | None = None

    def permission_keys(self) -> list[str]:
        return [f"{self.key}:{action}" for action in self.actions]


@dataclass(frozen=True, slots=True)
class ModuleDef:
    key: str
    label: str
    resources: tuple[ResourceDef, ...]
    # Core modules cannot be switched off in school settings (legacy permission_group.system).
    is_core: bool = False
    phase: str = "later"
    legacy: str | None = None


@dataclass(frozen=True, slots=True)
class PortalFeature:
    """Student/parent portal feature toggle (legacy ``permission_student``)."""

    key: str
    label: str
    student: bool = True
    parent: bool = True
    module: str | None = None


def _r(key: str, label: str, codes: str, legacy: str | None = None) -> ResourceDef:
    actions = tuple(_ACTION_CODES[c] for c in codes)
    return ResourceDef(key=key, label=label, actions=actions, legacy=legacy or key)


def _m(
    key: str,
    label: str,
    *resources: ResourceDef,
    core: bool = False,
    phase: str = "later",
    legacy: str | None = None,
) -> ModuleDef:
    return ModuleDef(key, label, tuple(resources), core, phase, legacy or key)


CATALOG: tuple[ModuleDef, ...] = (
    _m(
        "system_settings",
        "System Settings",
        _r("general_setting", "General Setting", "VE"),
        _r("academic_year", "Academic Years (Sessions)", "VAED", "session_setting"),
        _r("role", "Roles & Permissions", "VAED", "superadmin"),
        _r("user_account", "User Accounts", "VAED", "user_status"),
        _r("module_setting", "Modules", "VE", "superadmin"),
        _r("notification_setting", "Notification Setting", "VE"),
        _r("sms_setting", "SMS Setting", "VE"),
        _r("email_setting", "Email Setting", "VE"),
        _r("payment_method", "Payment Methods", "VE", "payment_methods"),
        _r("front_cms_setting", "Front CMS Setting", "VE"),
        _r("print_header_footer", "Print Header Footer", "VE"),
        _r("language", "Languages", "VAED", "languages"),
        _r("language_switcher", "Language Switcher", "V"),
        _r("currency", "Currency", "VE"),
        _r("currency_switcher", "Currency Switcher", "V"),
        _r("custom_field", "Custom Fields", "VAED", "custom_fields"),
        _r("system_field", "System Fields", "VE", "system_fields"),
        _r("student_profile_update", "Student Profile Update", "VE"),
        _r("backup", "Backup", "VAD"),
        _r("restore", "Restore", "V"),
        _r("file", "Files & Uploads", "VAD", "file_types"),
        _r("audit_log", "Audit Trail", "V", "audit_trail_report"),
        _r("user_log", "User Login Log", "V"),
        core=True,
        phase="1",
    ),
    _m(
        "student_information",
        "Student Information",
        _r("student", "Student", "VAED"),
        _r("student_import", "Import Student", "VA", "import_student"),
        _r("student_category", "Student Categories", "VAED", "student_categories"),
        _r("student_house", "Student Houses", "VAED", "student_houses"),
        _r("disable_student", "Disable Student", "VE"),
        _r("disable_reason", "Disable Reason", "VAED"),
        _r("student_timeline", "Student Timeline", "VAED"),
        core=True,
        phase="1",
    ),
    _m(
        "academics",
        "Academics",
        _r("class", "Class", "VAED"),
        _r("section", "Section", "VAED"),
        _r("subject", "Subject", "VAED"),
        _r("subject_group", "Subject Group", "VAED"),
        _r("class_teacher", "Assign Class Teacher", "VAED", "assign_class_teacher"),
        _r("class_timetable", "Class Timetable", "VE"),
        _r("teacher_timetable", "Teachers Timetable", "V", "teachers_time_table"),
        _r("promote_student", "Promote Student", "VE"),
        core=True,
        phase="1",
    ),
    _m(
        "multi_class",
        "Multi Class",
        _r("multi_class_student", "Multi Class Student", "VAED"),
        phase="1",
    ),
    _m(
        "online_admission",
        "Online Admission",
        _r("online_admission", "Online Admission", "VED"),
        phase="1",
    ),
    _m(
        "student_attendance",
        "Student Attendance",
        _r("student_attendance", "Student / Period Attendance", "VAE"),
        _r("attendance_by_date", "Attendance By Date", "V"),
        _r("student_leave", "Approve Student Leave", "VAED", "approve_leave"),
        phase="1",
    ),
    _m(
        "examination",
        "Examination",
        _r("exam_group", "Exam Group", "VAED"),
        _r("exam", "Exam", "VAED"),
        _r("exam_subject", "Exam Subject", "VE"),
        _r("exam_schedule", "Exam Schedule", "V"),
        _r("exam_student", "Assign / View Student", "VE", "exam_assign_view_student"),
        _r("exam_marks", "Exam Marks", "VE"),
        _r("marks_import", "Marks Import", "VA"),
        _r("marks_grade", "Marks Grade", "VAED"),
        _r("marks_division", "Marks Division", "VAED"),
        _r("exam_publish", "Exam Publish", "VE"),
        _r("link_exam", "Link Exam", "VE"),
        _r("generate_rank", "Generate Rank", "VE"),
        _r("exam_result", "Exam Result", "V"),
        _r("design_admit_card", "Design Admit Card", "VAED"),
        _r("print_admit_card", "Print Admit Card", "V"),
        _r("design_marksheet", "Design Marksheet", "VAED"),
        _r("print_marksheet", "Print Marksheet", "V"),
        phase="1",
    ),
    _m(
        "fees_collection",
        "Fees Collection",
        _r("collect_fees", "Collect Fees", "VAD"),
        _r("fees_type", "Fees Type", "VAED"),
        _r("fees_group", "Fees Group", "VAED"),
        _r("fees_master", "Fees Master", "VAED"),
        _r("fees_group_assign", "Fees Group Assign", "VE"),
        _r("fees_discount", "Fees Discount", "VAED"),
        _r("fees_discount_assign", "Fees Discount Assign", "VE"),
        _r("fees_carry_forward", "Fees Carry Forward", "VE"),
        _r("fees_reminder", "Fees Reminder", "VE"),
        _r("search_fees_payment", "Search Fees Payment", "V"),
        _r("search_due_fees", "Search Due Fees", "V"),
        _r("offline_bank_payment", "Offline Bank Payments", "VE", "offline_bank_payments"),
        phase="1",
    ),
    _m(
        "income",
        "Income",
        _r("income", "Income", "VAED"),
        _r("income_head", "Income Head", "VAED"),
        _r("search_income", "Search Income", "V"),
        phase="1",
    ),
    _m(
        "expense",
        "Expense",
        _r("expense", "Expense", "VAED"),
        _r("expense_head", "Expense Head", "VAED"),
        _r("search_expense", "Search Expense", "V"),
        phase="1",
    ),
    _m(
        "human_resource",
        "Human Resource",
        _r("staff", "Staff", "VAED"),
        _r("disable_staff", "Disable Staff", "VE"),
        _r(
            "staff_profile_other", "Can See Other Users Profile", "V", "can_see_other_users_profile"
        ),
        _r("staff_timeline", "Staff Timeline", "VAED"),
        _r("department", "Department", "VAED"),
        _r("designation", "Designation", "VAED"),
        _r("staff_attendance", "Staff Attendance", "VAE"),
        _r("leave_type", "Leave Types", "VAED", "leave_types"),
        _r("staff_leave_request", "Apply Leave", "VA", "apply_leave"),
        _r("staff_leave_approval", "Approve Leave Request", "VED", "approve_leave_request"),
        _r("staff_payroll", "Staff Payroll", "VAED"),
        _r("teacher_rating", "Teachers Rating", "VED", "teachers_rating"),
        core=True,
        phase="1",
    ),
    _m(
        "communicate",
        "Communicate",
        _r("notice_board", "Notice Board", "VAED"),
        _r("email", "Send Email", "VA"),
        _r("sms", "Send SMS", "VA"),
        _r("email_template", "Email Template", "VAED"),
        _r("sms_template", "SMS Template", "VAED"),
        _r("email_sms_log", "Email / SMS Log", "V"),
        _r("schedule_email_sms_log", "Schedule Email SMS Log", "VE"),
        _r("login_credentials_send", "Login Credentials Send", "VA"),
        phase="1",
    ),
    _m(
        "dashboard_and_widgets",
        "Dashboard and Widgets",
        _r("academic_year_switch", "Quick Session Change", "V", "quick_session_change"),
        _r(
            "fees_collection_expense_monthly_chart",
            "Fees Collection And Expense Monthly Chart",
            "V",
            "fees_collection_and_expense_monthly_chart",
        ),
        _r(
            "fees_collection_expense_yearly_chart",
            "Fees Collection And Expense Yearly Chart",
            "V",
            "fees_collection_and_expense_yearly_chart",
        ),
        _r(
            "monthly_fees_collection_widget",
            "Monthly Fees Collection Widget",
            "V",
            "Monthly fees_collection_widget",
        ),
        _r("monthly_expense_widget", "Monthly Expense Widget", "V"),
        _r("student_count_widget", "Student Count Widget", "V"),
        _r("staff_role_count_widget", "Staff Role Count Widget", "V"),
        _r(
            "fees_awaiting_payment_widget",
            "Fees Awaiting Payment Widget",
            "V",
            "fees_awaiting_payment_widegts",
        ),
        _r("converted_leads_widget", "Converted Leads Widget", "V", "conveted_leads_widegts"),
        _r("fees_overview_widget", "Fees Overview Widget", "V", "fees_overview_widegts"),
        _r("enquiry_overview_widget", "Enquiry Overview Widget", "V", "enquiry_overview_widegts"),
        _r("library_overview_widget", "Library Overview Widget", "V", "book_overview_widegts"),
        _r(
            "today_attendance_widget",
            "Student Today Attendance Widget",
            "V",
            "today_attendance_widegts",
        ),
        _r("income_donut_graph", "Income Donut Graph", "V"),
        _r("expense_donut_graph", "Expense Donut Graph", "V"),
        _r(
            "staff_present_today_widget",
            "Staff Present Today Widget",
            "V",
            "staff_present_today_widegts",
        ),
        _r(
            "student_present_today_widget",
            "Student Present Today Widget",
            "V",
            "student_present_today_widegts",
        ),
        _r("student_head_count_widget", "Student Head Count Widget", "V"),
        _r(
            "staff_approved_leave_widget",
            "Staff Approved Leave Widget",
            "V",
            "staff_approved_leave_widegts",
        ),
        _r(
            "student_approved_leave_widget",
            "Student Approved Leave Widget",
            "V",
            "student_approved_leave_widegts",
        ),
        core=True,
        phase="1",
    ),
    _m(
        "reports",
        "Reports",
        _r("student_report", "Student Report", "V"),
        _r("guardian_report", "Guardian Report", "V"),
        _r("student_history", "Student History", "V"),
        _r("student_login_credential_report", "Student Login Credential Report", "V"),
        _r("class_subject_report", "Class Subject Report", "V"),
        _r("admission_report", "Admission Report", "V"),
        _r("sibling_report", "Sibling Report", "V"),
        _r("student_profile", "Student Profile", "V"),
        _r("student_gender_ratio_report", "Student Gender Ratio Report", "V"),
        _r("student_teacher_ratio_report", "Student Teacher Ratio Report", "V"),
        _r("online_admission_report", "Online Admission Report", "V"),
        _r(
            "homework_evaluation_report",
            "Homework Evaluation Report",
            "V",
            "homehork_evaluation_report",
        ),
        _r("fees_statement", "Fees Statement", "V"),
        _r("balance_fees_report", "Balance Fees Report", "V"),
        _r("balance_fees_report_with_remark", "Balance Fees Report With Remark", "V"),
        _r("balance_fees_statement", "Balance Fees Statement", "V"),
        _r("fees_collection_report", "Fees Collection Report", "V"),
        _r("online_fees_collection_report", "Online Fees Collection Report", "V"),
        _r("daily_collection_report", "Daily Collection Report", "V"),
        _r("income_report", "Income Report", "V"),
        _r("income_group_report", "Income Group Report", "V"),
        _r("expense_report", "Expense Report", "V"),
        _r("expense_group_report", "Expense Group Report", "V"),
        _r("payroll_report", "Payroll Report", "V"),
        _r("attendance_report", "Attendance Report", "V"),
        _r("student_attendance_type_report", "Student Attendance Type Report", "V"),
        _r("student_period_attendance_report", "Student / Period Attendance Report", "V"),
        _r("daily_attendance_report", "Daily Attendance Report", "V"),
        _r("biometric_attendance_log", "Biometric Attendance Log", "V"),
        _r("staff_attendance_report", "Staff Attendance Report", "V"),
        _r("staff_report", "Staff Report", "V"),
        _r("exam_marks_report", "Exam Marks Report", "V"),
        _r("rank_report", "Rank Report", "V"),
        _r("online_exam_wise_report", "Online Exam Wise Report", "V"),
        _r("online_exams_report", "Online Exams Report", "V"),
        _r("online_exams_attempt_report", "Online Exams Attempt Report", "V"),
        _r("online_exams_rank_report", "Online Exams Rank Report", "V"),
        _r("syllabus_status_report", "Syllabus Status Report", "V"),
        _r("teacher_syllabus_status_report", "Teacher Syllabus Status Report", "V"),
        _r("transport_report", "Transport Report", "V"),
        _r("hostel_report", "Hostel Report", "V"),
        _r("book_issue_report", "Book Issue Report", "V"),
        _r("book_due_report", "Book Due Report", "V"),
        _r("book_inventory_report", "Book Inventory Report", "V"),
        _r("book_issue_return_report", "Book Issue Return Report", "V"),
        _r("stock_report", "Stock Report", "V"),
        _r("add_item_report", "Add Item Report", "V"),
        _r("issue_item_report", "Issue Item Report", "V"),
        _r("alumni_report", "Alumni Report", "V"),
        core=True,
        phase="1",
    ),
    # ---- Later phases -------------------------------------------------------------------
    _m(
        "download_center",
        "Download Center",
        _r("content", "Upload Content", "VAD", "upload_content"),
        _r("content_type", "Content Type", "VAED"),
        _r("content_share", "Content Share List", "VD", "content_share_list"),
        _r("video_tutorial", "Video Tutorial", "VAED"),
    ),
    _m(
        "library",
        "Library",
        _r("book", "Books List", "VAED", "books"),
        _r("book_import", "Import Book", "VA", "import_book"),
        _r("book_issue_return", "Issue Return", "VAE", "issue_return"),
        _r("library_member_student", "Add Student Member", "VAD", "add_student"),
        _r("library_member_staff", "Add Staff Member", "VAD", "add_staff_member"),
    ),
    _m(
        "inventory",
        "Inventory",
        _r("item_category", "Item Category", "VAED"),
        _r("item", "Item", "VAED"),
        _r("item_store", "Item Store", "VAED", "store"),
        _r("item_supplier", "Item Supplier", "VAED", "supplier"),
        _r("item_stock", "Add Item Stock", "VAED"),
        _r("issue_item", "Issue Item", "VAED"),
    ),
    _m(
        "transport",
        "Transport",
        _r("route", "Routes", "VAED", "routes"),
        _r("vehicle", "Vehicle", "VAED"),
        _r("assign_vehicle", "Assign Vehicle", "VAED"),
        _r("pickup_point", "Pickup Point", "VAED"),
        _r("route_pickup_point", "Route Pickup Point", "VAED"),
        _r("transport_fees_master", "Transport Fees Master", "VE"),
        _r("student_transport_fees", "Student Transport Fees", "VAE"),
    ),
    _m(
        "hostel",
        "Hostel",
        _r("hostel", "Hostel", "VAED"),
        _r("room_type", "Room Type", "VAED"),
        _r("hostel_room", "Hostel Rooms", "VAED", "hostel_rooms"),
    ),
    _m(
        "front_cms",
        "Front CMS",
        _r("cms_menu", "Menus", "VAED", "menus"),
        _r("cms_page", "Pages", "VAED", "pages"),
        _r("cms_event", "Event", "VAED", "event"),
        _r("cms_gallery", "Gallery", "VAED", "gallery"),
        _r("cms_news", "News", "VAED", "notice"),
        _r("cms_media", "Media Manager", "VAD", "media_manager"),
        _r("cms_banner", "Banner Images", "VAD", "banner_images"),
    ),
    _m(
        "front_office",
        "Front Office",
        _r("admission_enquiry", "Admission Enquiry", "VAED"),
        _r(
            "admission_enquiry_follow_up",
            "Follow Up Admission Enquiry",
            "VAD",
            "follow_up_admission_enquiry",
        ),
        _r("visitor_book", "Visitor Book", "VAED"),
        _r("phone_call_log", "Phone Call Log", "VAED"),
        _r("postal_dispatch", "Postal Dispatch", "VAED"),
        _r("postal_receive", "Postal Receive", "VAED"),
        _r("complaint", "Complaint", "VAED"),
        _r("front_office_setup", "Setup Front Office", "VAED", "setup_font_office"),
    ),
    _m(
        "homework",
        "Homework",
        _r("homework", "Homework", "VAED"),
        _r("homework_evaluation", "Homework Evaluation", "VA"),
        _r("daily_assignment", "Daily Assignment", "VE"),
    ),
    _m(
        "lesson_plan",
        "Lesson Plan",
        _r("lesson", "Lesson", "VAED"),
        _r("topic", "Topic", "VAED"),
        _r("lesson_plan", "Manage Lesson Plan", "VAE", "manage_lesson_plan"),
        _r("syllabus_status", "Manage Syllabus Status", "VE", "manage_syllabus_status"),
        _r("lesson_plan_comment", "Lesson Plan Comments", "VAD", "lesson_plan_comments"),
        _r("copy_old_lesson", "Copy Old Lessons", "VA"),
    ),
    _m(
        "online_examination",
        "Online Examination",
        _r("online_exam", "Online Examination", "VAED", "online_examination"),
        _r("question_bank", "Question Bank", "VAED"),
        _r("question_import", "Import Question", "VA", "import_question"),
        _r("online_exam_question", "Add Questions in Exam", "VE", "add_questions_in_exam"),
        _r("online_exam_student", "Assign / View Student", "VE", "online_assign_view_student"),
    ),
    _m(
        "certificate",
        "Certificate",
        _r("student_certificate", "Student Certificate", "VAED"),
        _r("generate_certificate", "Generate Certificate", "V"),
        _r("student_id_card", "Student ID Card", "VAED"),
        _r("generate_id_card", "Generate ID Card", "V"),
        _r("staff_id_card", "Staff ID Card", "VAED"),
        _r("generate_staff_id_card", "Generate Staff ID Card", "V"),
    ),
    _m(
        "calendar_to_do_list",
        "Calendar To Do List",
        _r("calendar_todo", "Calendar To Do List", "VAED", "calendar_to_do_list"),
    ),
    _m(
        "annual_calendar",
        "Annual Calendar",
        _r("annual_calendar", "Annual Calendar", "VAED"),
        _r("holiday_type", "Holiday Type", "VAED"),
    ),
    _m(
        "alumni",
        "Alumni",
        _r("alumni", "Manage Alumni", "VAED", "manage_alumni"),
        _r("alumni_event", "Alumni Events", "VAED", "events"),
    ),
    _m("chat", "Chat", _r("chat", "Chat", "V")),
    _m(
        "student_cv",
        "Student CV",
        _r("cv_download", "Download CV", "V", "download_cv"),
        _r("cv_build", "Build CV", "VAD", "build_cv"),
        _r("cv_setting", "CV Setting", "VE", "download_cv_setting"),
    ),
)

# Student / parent portal feature toggles (legacy ``permission_student``), with legacy
# default on/off per panel.
PORTAL_FEATURES: tuple[PortalFeature, ...] = (
    PortalFeature("fees", "Fees", module="fees_collection"),
    PortalFeature("class_timetable", "Class Timetable", module="academics"),
    PortalFeature("homework", "Homework", module="homework"),
    PortalFeature("download_center", "Download Center", module="download_center"),
    PortalFeature("attendance", "Attendance", module="student_attendance"),
    PortalFeature("examinations", "Examinations", module="examination"),
    PortalFeature("notice_board", "Notice Board", module="communicate"),
    PortalFeature("library", "Library", module="library"),
    PortalFeature("transport_routes", "Transport Routes", module="transport"),
    PortalFeature("hostel_rooms", "Hostel Rooms", module="hostel"),
    PortalFeature("calendar_to_do_list", "Calendar To Do List", module="calendar_to_do_list"),
    PortalFeature("online_examination", "Online Examination", module="online_examination"),
    PortalFeature("teachers_rating", "Teachers Rating"),
    PortalFeature("chat", "Chat", module="chat"),
    PortalFeature("multi_class", "Multi Class", module="multi_class"),
    PortalFeature("lesson_plan", "Lesson Plan", module="lesson_plan"),
    PortalFeature("syllabus_status", "Syllabus Status", module="lesson_plan"),
    PortalFeature("apply_leave", "Apply Leave"),
    PortalFeature("visitor_book", "Visitor Book"),
    PortalFeature("student_timeline", "Student Timeline"),
)


@dataclass(frozen=True)
class _Index:
    resources: dict[str, ResourceDef] = field(default_factory=dict)
    module_of: dict[str, str] = field(default_factory=dict)
    keys: frozenset[str] = frozenset()


@cache
def _index() -> _Index:
    resources: dict[str, ResourceDef] = {}
    module_of: dict[str, str] = {}
    for module in CATALOG:
        for resource in module.resources:
            if resource.key in resources:
                raise RuntimeError(f"Duplicate permission resource key: {resource.key}")
            resources[resource.key] = resource
            module_of[resource.key] = module.key
    keys = frozenset(k for r in resources.values() for k in r.permission_keys())
    return _Index(resources=resources, module_of=module_of, keys=keys)


def iter_resources() -> Iterator[tuple[ModuleDef, ResourceDef]]:
    for module in CATALOG:
        for resource in module.resources:
            yield module, resource


def all_permission_keys() -> frozenset[str]:
    """Every ``resource:action`` in the catalog (what a superadmin effectively has)."""
    return _index().keys


def permission_key(resource: str, action: str | Action) -> str:
    return f"{resource}:{Action(action).value}"


def is_valid_permission(resource: str, action: str | Action) -> bool:
    try:
        return permission_key(resource, action) in _index().keys
    except ValueError:
        return False


def get_resource(key: str) -> ResourceDef | None:
    return _index().resources.get(key)


def module_for_resource(key: str) -> str | None:
    return _index().module_of.get(key)


def module_keys() -> list[str]:
    return [m.key for m in CATALOG]


def core_module_keys() -> frozenset[str]:
    return frozenset(m.key for m in CATALOG if m.is_core)


def portal_feature_keys() -> list[str]:
    return [f.key for f in PORTAL_FEATURES]
