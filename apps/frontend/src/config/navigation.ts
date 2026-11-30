/**
 * Admin sidebar: the complete menu for every module (phase 1 and later).
 *
 * - Labels: `nav.groups.<group.key>` and `nav.items.<item.key>` in src/messages/*.json.
 * - `permission`: shown when the user has ANY of the listed "resource:view" keys
 *   (superadmin sees everything). Keys come from ./resources.ts only.
 * - `module`: hidden when the module is switched off in settings (defaults to the
 *   group's module; `null` = always on).
 * - `status`: "planned" items show a "Coming soon" badge and route to the generic
 *   placeholder page (src/app/(admin)/admin/[...slug]). A module agent flips its items
 *   to "ready" when the real page exists.
 * - `attendanceMode`: item only shown for that school attendance mode (legacy behaviour).
 */
import {
  Banknote,
  BookOpen,
  BookOpenCheck,
  Building,
  Bus,
  CalendarCheck,
  ClipboardList,
  CreditCard,
  Download,
  FileBadge,
  FlaskConical,
  GraduationCap,
  LayoutDashboard,
  LineChart,
  ListChecks,
  Megaphone,
  MonitorCheck,
  Newspaper,
  Package,
  Receipt,
  School,
  Settings,
  UserPlus,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { ModuleKey, PermissionKey } from "./resources";

export type NavStatus = "ready" | "planned";

export interface NavItem {
  /** Unique across the whole menu; i18n key `nav.items.<key>`. */
  key: string;
  href: `/admin${string}`;
  /** Any-of. Omit for items every staff user can see. */
  permission?: PermissionKey | readonly PermissionKey[];
  /** Overrides the group's module. */
  module?: ModuleKey | null;
  status: NavStatus;
  attendanceMode?: "daily" | "period";
}

export interface NavGroup {
  /** i18n key `nav.groups.<key>`. */
  key: string;
  icon: LucideIcon;
  module: ModuleKey | null;
  items: readonly NavItem[];
}

export const DASHBOARD_ITEM = {
  key: "dashboard",
  href: "/admin",
  icon: LayoutDashboard,
  status: "ready",
} as const;

export const NAVIGATION: readonly NavGroup[] = [
  {
    key: "front_office",
    icon: Building,
    module: "front_office",
    items: [
      {
        key: "admission_enquiries",
        href: "/admin/front-office/enquiries",
        permission: "admission_enquiry:view",
        status: "ready",
      },
      {
        key: "visitors",
        href: "/admin/front-office/visitors",
        permission: "visitor_book:view",
        status: "ready",
      },
      {
        key: "phone_call_logs",
        href: "/admin/front-office/phone-calls",
        permission: "phone_call_log:view",
        status: "ready",
      },
      {
        key: "postal_dispatch",
        href: "/admin/front-office/postal-dispatch",
        permission: "postal_dispatch:view",
        status: "ready",
      },
      {
        key: "postal_receive",
        href: "/admin/front-office/postal-receive",
        permission: "postal_receive:view",
        status: "ready",
      },
      {
        key: "complaints",
        href: "/admin/front-office/complaints",
        permission: "complaint:view",
        status: "ready",
      },
      {
        key: "front_office_setup",
        href: "/admin/front-office/setup",
        permission: "front_office_setup:view",
        status: "ready",
      },
    ],
  },
  {
    key: "student_information",
    icon: UserPlus,
    module: "student_information",
    items: [
      {
        key: "student_details",
        href: "/admin/students",
        permission: "student:view",
        status: "ready",
      },
      {
        key: "student_admission",
        href: "/admin/students/new",
        permission: "student:add",
        status: "ready",
      },
      {
        key: "student_import",
        href: "/admin/students/import",
        permission: "student_import:view",
        status: "ready",
      },
      {
        key: "online_admissions",
        href: "/admin/admissions",
        permission: "online_admission:view",
        module: "online_admission",
        status: "ready",
      },
      {
        key: "disabled_students",
        href: "/admin/students/disabled",
        permission: "disable_student:view",
        status: "ready",
      },
      {
        key: "multi_class_students",
        href: "/admin/students/multi-class",
        permission: "multi_class_student:view",
        module: "multi_class",
        status: "ready",
      },
      {
        key: "bulk_delete_students",
        href: "/admin/students/bulk-delete",
        permission: "student:delete",
        status: "ready",
      },
      {
        key: "student_categories",
        href: "/admin/students/categories",
        permission: "student_category:view",
        status: "ready",
      },
      {
        key: "student_houses",
        href: "/admin/students/houses",
        permission: "student_house:view",
        status: "ready",
      },
      {
        key: "disable_reasons",
        href: "/admin/students/disable-reasons",
        permission: "disable_reason:view",
        status: "ready",
      },
      {
        key: "student_cv_build",
        href: "/admin/students/cv",
        permission: "cv_build:view",
        module: "student_cv",
        status: "ready",
      },
      {
        key: "student_cv_download",
        href: "/admin/students/cv/download",
        permission: "cv_download:view",
        module: "student_cv",
        status: "ready",
      },
    ],
  },
  {
    key: "fees_collection",
    icon: Banknote,
    module: "fees_collection",
    items: [
      {
        key: "collect_fees",
        href: "/admin/fees/collect",
        permission: "collect_fees:view",
        status: "ready",
      },
      {
        key: "search_fee_payments",
        href: "/admin/fees/payments",
        permission: "search_fees_payment:view",
        status: "ready",
      },
      {
        key: "search_due_fees",
        href: "/admin/fees/due",
        permission: "search_due_fees:view",
        status: "ready",
      },
      {
        key: "fee_structures",
        href: "/admin/fees/masters",
        permission: "fees_master:view",
        status: "ready",
      },
      {
        key: "fee_groups",
        href: "/admin/fees/groups",
        permission: "fees_group:view",
        status: "ready",
      },
      {
        key: "fee_types",
        href: "/admin/fees/types",
        permission: "fees_type:view",
        status: "ready",
      },
      {
        key: "fee_discounts",
        href: "/admin/fees/discounts",
        permission: "fees_discount:view",
        status: "ready",
      },
      {
        key: "fee_carry_forward",
        href: "/admin/fees/carry-forward",
        permission: "fees_carry_forward:view",
        status: "ready",
      },
      {
        key: "fee_reminders",
        href: "/admin/fees/reminders",
        permission: "fees_reminder:view",
        status: "ready",
      },
    ],
  },
  {
    key: "online_payments",
    icon: CreditCard,
    module: "fees_collection",
    items: [
      {
        key: "offline_payments",
        href: "/admin/payments/offline",
        permission: "offline_bank_payment:view",
        status: "ready",
      },
      {
        key: "online_payments",
        href: "/admin/payments/online",
        permission: "search_fees_payment:view",
        status: "ready",
      },
    ],
  },
  {
    key: "income",
    icon: Wallet,
    module: "income",
    items: [
      { key: "income_add", href: "/admin/income", permission: "income:view", status: "ready" },
      {
        key: "income_search",
        href: "/admin/income/search",
        permission: "search_income:view",
        status: "ready",
      },
      {
        key: "income_heads",
        href: "/admin/income/heads",
        permission: "income_head:view",
        status: "ready",
      },
    ],
  },
  {
    key: "expense",
    icon: Receipt,
    module: "expense",
    items: [
      {
        key: "expense_add",
        href: "/admin/expenses",
        permission: "expense:view",
        status: "ready",
      },
      {
        key: "expense_search",
        href: "/admin/expenses/search",
        permission: "search_expense:view",
        status: "ready",
      },
      {
        key: "expense_heads",
        href: "/admin/expenses/heads",
        permission: "expense_head:view",
        status: "ready",
      },
    ],
  },
  {
    key: "attendance",
    icon: CalendarCheck,
    module: "student_attendance",
    items: [
      {
        key: "student_attendance",
        href: "/admin/attendance",
        permission: "student_attendance:view",
        attendanceMode: "daily",
        status: "ready",
      },
      {
        key: "attendance_by_date",
        href: "/admin/attendance/by-date",
        permission: "attendance_by_date:view",
        attendanceMode: "daily",
        status: "ready",
      },
      {
        key: "period_attendance",
        href: "/admin/attendance/period",
        permission: "student_attendance:view",
        attendanceMode: "period",
        status: "ready",
      },
      {
        key: "period_attendance_by_date",
        href: "/admin/attendance/period/by-date",
        permission: "attendance_by_date:view",
        attendanceMode: "period",
        status: "ready",
      },
      {
        key: "student_leave",
        href: "/admin/attendance/leave",
        permission: "student_leave:view",
        status: "ready",
      },
    ],
  },
  {
    key: "examinations",
    icon: ClipboardList,
    module: "examination",
    items: [
      {
        key: "exam_groups",
        href: "/admin/exams/groups",
        permission: "exam_group:view",
        status: "ready",
      },
      {
        key: "exam_schedule",
        href: "/admin/exams/schedule",
        permission: "exam_schedule:view",
        status: "ready",
      },
      {
        key: "exam_results",
        href: "/admin/exams/results",
        permission: "exam_result:view",
        status: "ready",
      },
      {
        key: "admit_card_design",
        href: "/admin/exams/admit-cards",
        permission: "design_admit_card:view",
        status: "ready",
      },
      {
        key: "admit_card_print",
        href: "/admin/exams/admit-cards/print",
        permission: "print_admit_card:view",
        status: "ready",
      },
      {
        key: "marksheet_design",
        href: "/admin/exams/marksheets",
        permission: "design_marksheet:view",
        status: "ready",
      },
      {
        key: "marksheet_print",
        href: "/admin/exams/marksheets/print",
        permission: "print_marksheet:view",
        status: "ready",
      },
      {
        key: "grades",
        href: "/admin/exams/grades",
        permission: "marks_grade:view",
        status: "ready",
      },
      {
        key: "marks_divisions",
        href: "/admin/exams/marks-divisions",
        permission: "marks_division:view",
        status: "ready",
      },
    ],
  },
  {
    key: "online_examinations",
    icon: MonitorCheck,
    module: "online_examination",
    items: [
      {
        key: "online_exams",
        href: "/admin/online-exams",
        permission: "online_exam:view",
        status: "ready",
      },
      {
        key: "question_bank",
        href: "/admin/online-exams/questions",
        permission: "question_bank:view",
        status: "ready",
      },
    ],
  },
  {
    key: "lesson_plan",
    icon: ListChecks,
    module: "lesson_plan",
    items: [
      {
        key: "copy_old_lessons",
        href: "/admin/lesson-plan/copy",
        permission: "copy_old_lesson:view",
        status: "ready",
      },
      {
        key: "manage_lesson_plan",
        href: "/admin/lesson-plan",
        permission: "lesson_plan:view",
        status: "ready",
      },
      {
        key: "manage_syllabus_status",
        href: "/admin/lesson-plan/syllabus-status",
        permission: "syllabus_status:view",
        status: "ready",
      },
      {
        key: "lessons",
        href: "/admin/lesson-plan/lessons",
        permission: "lesson:view",
        status: "ready",
      },
      {
        key: "topics",
        href: "/admin/lesson-plan/topics",
        permission: "topic:view",
        status: "ready",
      },
    ],
  },
  {
    key: "academics",
    icon: GraduationCap,
    module: "academics",
    items: [
      {
        key: "class_timetable",
        href: "/admin/academics/timetable",
        permission: "class_timetable:view",
        status: "ready",
      },
      {
        key: "teacher_timetable",
        href: "/admin/academics/teacher-timetable",
        permission: "teacher_timetable:view",
        status: "ready",
      },
      {
        key: "class_teachers",
        href: "/admin/academics/class-teachers",
        permission: "class_teacher:view",
        status: "ready",
      },
      {
        key: "promote_students",
        href: "/admin/academics/promote",
        permission: "promote_student:view",
        status: "ready",
      },
      {
        key: "subject_groups",
        href: "/admin/academics/subject-groups",
        permission: "subject_group:view",
        status: "ready",
      },
      {
        key: "subjects",
        href: "/admin/academics/subjects",
        permission: "subject:view",
        status: "ready",
      },
      {
        key: "classes",
        href: "/admin/academics/classes",
        permission: "class:view",
        status: "ready",
      },
      {
        key: "sections",
        href: "/admin/academics/sections",
        permission: "section:view",
        status: "ready",
      },
      {
        key: "annual_calendar",
        href: "/admin/academics/annual-calendar",
        permission: "annual_calendar:view",
        module: "annual_calendar",
        status: "ready",
      },
      {
        key: "holiday_types",
        href: "/admin/academics/holiday-types",
        permission: "holiday_type:view",
        module: "annual_calendar",
        status: "ready",
      },
    ],
  },
  {
    key: "human_resource",
    icon: Users,
    module: "human_resource",
    items: [
      {
        key: "staff_directory",
        href: "/admin/hr/staff",
        permission: "staff:view",
        status: "ready",
      },
      {
        key: "staff_attendance",
        href: "/admin/hr/attendance",
        permission: "staff_attendance:view",
        status: "ready",
      },
      {
        key: "payroll",
        href: "/admin/hr/payroll",
        permission: "staff_payroll:view",
        status: "ready",
      },
      {
        key: "approve_leave_requests",
        href: "/admin/hr/leave-requests",
        permission: "staff_leave_approval:view",
        status: "ready",
      },
      {
        key: "apply_leave",
        href: "/admin/hr/my-leave",
        permission: "staff_leave_request:view",
        status: "ready",
      },
      {
        key: "leave_types",
        href: "/admin/hr/leave-types",
        permission: "leave_type:view",
        status: "ready",
      },
      {
        key: "teacher_ratings",
        href: "/admin/hr/teacher-ratings",
        permission: "teacher_rating:view",
        status: "ready",
      },
      {
        key: "departments",
        href: "/admin/hr/departments",
        permission: "department:view",
        status: "ready",
      },
      {
        key: "designations",
        href: "/admin/hr/designations",
        permission: "designation:view",
        status: "ready",
      },
      {
        key: "disabled_staff",
        href: "/admin/hr/staff/disabled",
        permission: "disable_staff:view",
        status: "ready",
      },
    ],
  },
  {
    key: "communicate",
    icon: Megaphone,
    module: "communicate",
    items: [
      {
        key: "notice_board",
        href: "/admin/communicate/notices",
        permission: "notice_board:view",
        status: "ready",
      },
      {
        key: "send_email",
        href: "/admin/communicate/email",
        permission: "email:view",
        status: "ready",
      },
      {
        key: "send_sms",
        href: "/admin/communicate/sms",
        permission: "sms:view",
        status: "ready",
      },
      {
        key: "email_sms_log",
        href: "/admin/communicate/log",
        permission: "email_sms_log:view",
        status: "ready",
      },
      {
        key: "scheduled_messages",
        href: "/admin/communicate/scheduled",
        permission: "schedule_email_sms_log:view",
        status: "ready",
      },
      {
        key: "login_credentials_send",
        href: "/admin/communicate/login-credentials",
        permission: "login_credentials_send:view",
        status: "ready",
      },
      {
        key: "email_templates",
        href: "/admin/communicate/email-templates",
        permission: "email_template:view",
        status: "ready",
      },
      {
        key: "sms_templates",
        href: "/admin/communicate/sms-templates",
        permission: "sms_template:view",
        status: "ready",
      },
      {
        key: "calendar",
        href: "/admin/calendar",
        permission: "calendar_todo:view",
        module: "calendar_to_do_list",
        status: "ready",
      },
      {
        key: "chat",
        href: "/admin/chat",
        permission: "chat:view",
        module: "chat",
        status: "ready",
      },
    ],
  },
  {
    key: "download_center",
    icon: Download,
    module: "download_center",
    items: [
      {
        key: "upload_content",
        href: "/admin/downloads/content",
        permission: "content:view",
        status: "ready",
      },
      {
        key: "content_share_list",
        href: "/admin/downloads/shared",
        permission: "content_share:view",
        status: "ready",
      },
      {
        key: "content_types",
        href: "/admin/downloads/content-types",
        permission: "content_type:view",
        status: "ready",
      },
      {
        key: "video_tutorials",
        href: "/admin/downloads/videos",
        permission: "video_tutorial:view",
        status: "ready",
      },
    ],
  },
  {
    key: "homework",
    icon: FlaskConical,
    module: "homework",
    items: [
      { key: "homework", href: "/admin/homework", permission: "homework:view", status: "ready" },
      {
        key: "daily_assignments",
        href: "/admin/homework/daily-assignments",
        permission: "daily_assignment:view",
        status: "ready",
      },
    ],
  },
  {
    key: "library",
    icon: BookOpen,
    module: "library",
    items: [
      { key: "books", href: "/admin/library/books", permission: "book:view", status: "ready" },
      {
        key: "book_issue_return",
        href: "/admin/library/issue-return",
        permission: "book_issue_return:view",
        status: "ready",
      },
      {
        key: "library_student_members",
        href: "/admin/library/members/students",
        permission: "library_member_student:view",
        status: "ready",
      },
      {
        key: "library_staff_members",
        href: "/admin/library/members/staff",
        permission: "library_member_staff:view",
        status: "ready",
      },
    ],
  },
  {
    key: "inventory",
    icon: Package,
    module: "inventory",
    items: [
      {
        key: "issue_items",
        href: "/admin/inventory/issues",
        permission: "issue_item:view",
        status: "ready",
      },
      {
        key: "item_stock",
        href: "/admin/inventory/stock",
        permission: "item_stock:view",
        status: "ready",
      },
      { key: "items", href: "/admin/inventory/items", permission: "item:view", status: "ready" },
      {
        key: "item_categories",
        href: "/admin/inventory/categories",
        permission: "item_category:view",
        status: "ready",
      },
      {
        key: "item_stores",
        href: "/admin/inventory/stores",
        permission: "item_store:view",
        status: "ready",
      },
      {
        key: "item_suppliers",
        href: "/admin/inventory/suppliers",
        permission: "item_supplier:view",
        status: "ready",
      },
    ],
  },
  {
    key: "transport",
    icon: Bus,
    module: "transport",
    items: [
      {
        key: "transport_fees_master",
        href: "/admin/transport/fees",
        permission: "transport_fees_master:view",
        status: "ready",
      },
      {
        key: "pickup_points",
        href: "/admin/transport/pickup-points",
        permission: "pickup_point:view",
        status: "ready",
      },
      {
        key: "transport_routes",
        href: "/admin/transport/routes",
        permission: "route:view",
        status: "ready",
      },
      {
        key: "vehicles",
        href: "/admin/transport/vehicles",
        permission: "vehicle:view",
        status: "ready",
      },
      {
        key: "route_vehicles",
        href: "/admin/transport/route-vehicles",
        permission: "assign_vehicle:view",
        status: "ready",
      },
      {
        key: "route_pickup_points",
        href: "/admin/transport/route-pickup-points",
        permission: "route_pickup_point:view",
        status: "ready",
      },
      {
        key: "student_transport_fees",
        href: "/admin/transport/student-fees",
        permission: "student_transport_fees:view",
        status: "ready",
      },
    ],
  },
  {
    key: "hostel",
    icon: School,
    module: "hostel",
    items: [
      {
        key: "hostel_rooms",
        href: "/admin/hostel/rooms",
        permission: "hostel_room:view",
        status: "ready",
      },
      {
        key: "room_types",
        href: "/admin/hostel/room-types",
        permission: "room_type:view",
        status: "ready",
      },
      { key: "hostels", href: "/admin/hostel", permission: "hostel:view", status: "ready" },
    ],
  },
  {
    key: "certificate",
    icon: FileBadge,
    module: "certificate",
    items: [
      {
        key: "student_certificates",
        href: "/admin/certificates",
        permission: "student_certificate:view",
        status: "ready",
      },
      {
        key: "generate_certificate",
        href: "/admin/certificates/generate",
        permission: "generate_certificate:view",
        status: "ready",
      },
      {
        key: "student_id_cards",
        href: "/admin/id-cards/students",
        permission: "student_id_card:view",
        status: "ready",
      },
      {
        key: "generate_student_id_card",
        href: "/admin/id-cards/students/generate",
        permission: "generate_id_card:view",
        status: "ready",
      },
      {
        key: "staff_id_cards",
        href: "/admin/id-cards/staff",
        permission: "staff_id_card:view",
        status: "ready",
      },
      {
        key: "generate_staff_id_card",
        href: "/admin/id-cards/staff/generate",
        permission: "generate_staff_id_card:view",
        status: "ready",
      },
    ],
  },
  {
    key: "front_cms",
    icon: Newspaper,
    module: "front_cms",
    items: [
      {
        key: "cms_events",
        href: "/admin/cms/events",
        permission: "cms_event:view",
        status: "ready",
      },
      {
        key: "cms_gallery",
        href: "/admin/cms/gallery",
        permission: "cms_gallery:view",
        status: "ready",
      },
      { key: "cms_news", href: "/admin/cms/news", permission: "cms_news:view", status: "ready" },
      {
        key: "cms_media",
        href: "/admin/cms/media",
        permission: "cms_media:view",
        status: "ready",
      },
      {
        key: "cms_pages",
        href: "/admin/cms/pages",
        permission: "cms_page:view",
        status: "ready",
      },
      {
        key: "cms_menus",
        href: "/admin/cms/menus",
        permission: "cms_menu:view",
        status: "ready",
      },
      {
        key: "cms_banners",
        href: "/admin/cms/banners",
        permission: "cms_banner:view",
        status: "ready",
      },
    ],
  },
  {
    key: "alumni",
    icon: BookOpenCheck,
    module: "alumni",
    items: [
      { key: "manage_alumni", href: "/admin/alumni", permission: "alumni:view", status: "ready" },
      {
        key: "alumni_events",
        href: "/admin/alumni/events",
        permission: "alumni_event:view",
        status: "ready",
      },
    ],
  },
  {
    key: "reports",
    icon: LineChart,
    module: "reports",
    items: [
      {
        key: "report_student_information",
        href: "/admin/reports/students",
        permission: [
          "student_report:view",
          "guardian_report:view",
          "student_history:view",
          "student_login_credential_report:view",
          "class_subject_report:view",
          "admission_report:view",
          "sibling_report:view",
          "student_profile:view",
          "student_gender_ratio_report:view",
          "student_teacher_ratio_report:view",
          "online_admission_report:view",
        ],
        status: "ready",
      },
      {
        key: "report_finance",
        href: "/admin/reports/finance",
        permission: [
          "fees_statement:view",
          "balance_fees_report:view",
          "balance_fees_report_with_remark:view",
          "balance_fees_statement:view",
          "fees_collection_report:view",
          "online_fees_collection_report:view",
          "daily_collection_report:view",
          "income_report:view",
          "income_group_report:view",
          "expense_report:view",
          "expense_group_report:view",
        ],
        status: "ready",
      },
      {
        key: "report_attendance",
        href: "/admin/reports/attendance",
        permission: [
          "attendance_report:view",
          "student_attendance_type_report:view",
          "student_period_attendance_report:view",
          "daily_attendance_report:view",
          "biometric_attendance_log:view",
        ],
        module: "student_attendance",
        status: "ready",
      },
      {
        key: "report_examinations",
        href: "/admin/reports/exams",
        permission: ["exam_marks_report:view", "rank_report:view"],
        module: "examination",
        status: "ready",
      },
      {
        key: "report_online_examinations",
        href: "/admin/reports/online-exams",
        permission: [
          "online_exam_wise_report:view",
          "online_exams_report:view",
          "online_exams_attempt_report:view",
          "online_exams_rank_report:view",
        ],
        module: "online_examination",
        status: "ready",
      },
      {
        key: "report_lesson_plan",
        href: "/admin/reports/lesson-plan",
        permission: ["syllabus_status_report:view", "teacher_syllabus_status_report:view"],
        module: "lesson_plan",
        status: "ready",
      },
      {
        key: "report_human_resource",
        href: "/admin/reports/hr",
        permission: ["staff_report:view", "payroll_report:view", "staff_attendance_report:view"],
        status: "ready",
      },
      {
        key: "report_homework",
        href: "/admin/reports/homework",
        permission: ["homework_evaluation_report:view"],
        module: "homework",
        status: "ready",
      },
      {
        key: "report_library",
        href: "/admin/reports/library",
        permission: [
          "book_issue_report:view",
          "book_due_report:view",
          "book_inventory_report:view",
          "book_issue_return_report:view",
        ],
        module: "library",
        status: "ready",
      },
      {
        key: "report_inventory",
        href: "/admin/reports/inventory",
        permission: ["stock_report:view", "add_item_report:view", "issue_item_report:view"],
        module: "inventory",
        status: "ready",
      },
      {
        key: "report_transport",
        href: "/admin/reports/transport",
        permission: ["transport_report:view"],
        module: "transport",
        status: "ready",
      },
      {
        key: "report_hostel",
        href: "/admin/reports/hostel",
        permission: ["hostel_report:view"],
        module: "hostel",
        status: "ready",
      },
      {
        key: "report_alumni",
        href: "/admin/reports/alumni",
        permission: ["alumni_report:view"],
        module: "alumni",
        status: "ready",
      },
      {
        key: "report_user_log",
        href: "/admin/reports/user-log",
        permission: "user_log:view",
        status: "ready",
      },
    ],
  },
  {
    key: "system_settings",
    icon: Settings,
    module: null,
    items: [
      {
        key: "general_settings",
        href: "/admin/settings",
        permission: "general_setting:view",
        status: "ready",
      },
      {
        key: "modules",
        href: "/admin/settings/modules",
        permission: "module_setting:view",
        status: "ready",
      },
      {
        key: "academic_years",
        href: "/admin/settings/academic-years",
        permission: "academic_year:view",
        status: "ready",
      },
      {
        key: "roles_permissions",
        href: "/admin/settings/roles",
        permission: "role:view",
        status: "ready",
      },
      {
        key: "users",
        href: "/admin/settings/users",
        permission: "user_account:view",
        status: "ready",
      },
      {
        key: "audit_logs",
        href: "/admin/settings/audit-logs",
        permission: "audit_log:view",
        status: "ready",
      },
      {
        key: "notification_settings",
        href: "/admin/settings/notifications",
        permission: "notification_setting:view",
        status: "ready",
      },
      {
        key: "sms_settings",
        href: "/admin/settings/sms",
        permission: "sms_setting:view",
        status: "ready",
      },
      {
        key: "email_settings",
        href: "/admin/settings/email",
        permission: "email_setting:view",
        status: "ready",
      },
      {
        key: "payment_methods",
        href: "/admin/settings/payment-methods",
        permission: "payment_method:view",
        status: "ready",
      },
      {
        key: "print_header_footer",
        href: "/admin/settings/print-templates",
        permission: "print_header_footer:view",
        status: "ready",
      },
      {
        key: "front_cms_settings",
        href: "/admin/settings/front-cms",
        permission: "front_cms_setting:view",
        module: "front_cms",
        status: "ready",
      },
      {
        key: "online_admission_settings",
        href: "/admin/settings/online-admission",
        permission: "online_admission:edit",
        module: "online_admission",
        status: "ready",
      },
      {
        key: "student_profile_update",
        href: "/admin/settings/student-profile",
        permission: "student_profile_update:view",
        status: "ready",
      },
      {
        key: "languages",
        href: "/admin/settings/languages",
        permission: "language:view",
        status: "ready",
      },
      {
        key: "currencies",
        href: "/admin/settings/currencies",
        permission: "currency:view",
        status: "ready",
      },
      {
        key: "custom_fields",
        href: "/admin/settings/custom-fields",
        permission: "custom_field:view",
        status: "ready",
      },
      {
        key: "system_fields",
        href: "/admin/settings/system-fields",
        permission: "system_field:view",
        status: "ready",
      },
      {
        key: "file_types",
        href: "/admin/settings/files",
        permission: "file:view",
        status: "ready",
      },
      {
        key: "backup_restore",
        href: "/admin/settings/backups",
        permission: "backup:view",
        status: "ready",
      },
    ],
  },
];
