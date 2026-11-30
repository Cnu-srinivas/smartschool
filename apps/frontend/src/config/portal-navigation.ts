/**
 * Student / parent portal top navigation. Same rules as ./navigation.ts, except items
 * are gated by module toggles and the per-panel portal feature flags
 * (settings.student_portal / parent_portal) instead of RBAC. The backend enforces
 * ownership on every /portal endpoint.
 */
import {
  Bell,
  BookOpen,
  Bus,
  CalendarCheck,
  CalendarDays,
  CalendarPlus,
  CalendarRange,
  ClipboardList,
  Download,
  FileText,
  FlaskConical,
  Inbox,
  LayoutDashboard,
  MessagesSquare,
  MonitorCheck,
  NotebookText,
  School,
  Star,
  User,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { ModuleKey, PortalFeatureKey } from "./resources";
import type { NavStatus } from "./navigation";

export interface PortalNavItem {
  /** i18n key `portal.nav.<key>`. */
  key: string;
  href: `/portal${string}`;
  icon: LucideIcon;
  module: ModuleKey | null;
  /** Portal feature flag that must be on for the user's panel (student or parent). */
  feature: PortalFeatureKey | null;
  status: NavStatus;
}

export const PORTAL_NAVIGATION: readonly PortalNavItem[] = [
  {
    key: "dashboard",
    href: "/portal",
    icon: LayoutDashboard,
    module: null,
    feature: null,
    status: "ready",
  },
  {
    key: "profile",
    href: "/portal/profile",
    icon: User,
    module: null,
    feature: null,
    status: "ready",
  },
  {
    key: "fees",
    href: "/portal/fees",
    icon: Wallet,
    module: "fees_collection",
    feature: "fees",
    status: "ready",
  },
  {
    key: "timetable",
    href: "/portal/timetable",
    icon: CalendarDays,
    module: "academics",
    feature: "class_timetable",
    status: "ready",
  },
  {
    key: "attendance",
    href: "/portal/attendance",
    icon: CalendarCheck,
    module: "student_attendance",
    feature: "attendance",
    status: "ready",
  },
  {
    key: "leave",
    href: "/portal/leave",
    icon: CalendarPlus,
    module: "student_attendance",
    feature: "apply_leave",
    status: "ready",
  },
  {
    key: "exams",
    href: "/portal/exams",
    icon: ClipboardList,
    module: "examination",
    feature: "examinations",
    status: "ready",
  },
  {
    key: "online_exams",
    href: "/portal/online-exams",
    icon: MonitorCheck,
    module: "online_examination",
    feature: "online_examination",
    status: "ready",
  },
  {
    key: "homework",
    href: "/portal/homework",
    icon: FlaskConical,
    module: "homework",
    feature: "homework",
    status: "ready",
  },
  {
    key: "lesson_plan",
    href: "/portal/lesson-plan",
    icon: NotebookText,
    module: "lesson_plan",
    feature: null,
    status: "ready",
  },
  {
    key: "calendar",
    href: "/portal/calendar",
    icon: CalendarRange,
    module: "calendar_to_do_list",
    feature: "calendar_to_do_list",
    status: "ready",
  },
  {
    key: "notices",
    href: "/portal/notices",
    icon: Bell,
    module: "communicate",
    feature: "notice_board",
    status: "ready",
  },
  {
    key: "teachers",
    href: "/portal/teachers",
    icon: Star,
    module: null,
    feature: "teachers_rating",
    status: "ready",
  },
  {
    key: "chat",
    href: "/portal/chat",
    icon: MessagesSquare,
    module: "chat",
    feature: "chat",
    status: "ready",
  },
  {
    key: "notifications",
    href: "/portal/notifications",
    icon: Inbox,
    module: null,
    feature: null,
    status: "ready",
  },
  {
    key: "downloads",
    href: "/portal/downloads",
    icon: Download,
    module: "download_center",
    feature: "download_center",
    status: "ready",
  },
  {
    key: "library",
    href: "/portal/library",
    icon: BookOpen,
    module: "library",
    feature: "library",
    status: "ready",
  },
  {
    key: "transport",
    href: "/portal/transport",
    icon: Bus,
    module: "transport",
    feature: "transport_routes",
    status: "ready",
  },
  {
    key: "hostel",
    href: "/portal/hostel",
    icon: School,
    module: "hostel",
    feature: "hostel_rooms",
    status: "ready",
  },
  {
    // Student CV (phase 4): no portal feature flag exists; the page shows "not enabled"
    // unless the CV settings allow portal edit or download.
    key: "cv",
    href: "/portal/cv",
    icon: FileText,
    module: "student_cv",
    feature: null,
    status: "ready",
  },
];
