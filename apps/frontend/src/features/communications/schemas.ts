import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/communications/schemas.py */

export const CHANNELS = ["email", "sms", "in_app"] as const;
export type Channel = (typeof CHANNELS)[number];
export type TemplateChannel = "email" | "sms";
export type SendChannel = "email" | "sms";
export const MESSAGE_STATUSES = ["queued", "sent", "failed", "skipped"] as const;
export type MessageStatus = (typeof MESSAGE_STATUSES)[number];
export const SCHEDULE_STATUSES = [
  "scheduled",
  "processing",
  "sent",
  "cancelled",
  "failed",
] as const;
export type ScheduleStatus = (typeof SCHEDULE_STATUSES)[number];
export type RecipientType = "student" | "guardian" | "staff" | "user" | "address";

/* ------------------------------ Events / settings ------------------------------ */

export interface EventSettings {
  email_enabled: boolean;
  sms_enabled: boolean;
  in_app_enabled: boolean;
  send_to_student: boolean;
  send_to_guardian: boolean;
  send_to_staff: boolean;
}

export interface NotificationEvent {
  key: string;
  label: string;
  description: string;
  variables: string[];
  sample: Record<string, unknown>;
  audiences: string[];
  settings: EventSettings;
}

/* ---------------------------------- Templates --------------------------------- */

export interface Template {
  /** null = the built-in default of an event template. */
  id: number | null;
  channel: TemplateChannel;
  event_key: string | null;
  event_label: string | null;
  name: string;
  subject: string | null;
  body: string;
  provider_template_id: string | null;
  is_default: boolean;
  variables: string[];
  updated_at: string | null;
}

export interface TemplatePreviewRequest {
  channel: TemplateChannel;
  event_key?: string | null;
  subject?: string | null;
  body: string;
  context?: Record<string, unknown>;
}

export interface TemplatePreview {
  subject: string | null;
  html: string | null;
  text: string;
  characters: number;
  sms_segments: number | null;
}

export const templateFormSchema = z.object({
  name: z.string().trim().max(150, "too_long"),
  subject: z.string().max(255, "too_long"),
  body: z.string().trim().min(1, "required").max(20000, "too_long"),
  provider_template_id: z.string().trim().max(100, "too_long"),
});
export type TemplateFormValues = z.infer<typeof templateFormSchema>;

/* ---------------------------------- Audience ---------------------------------- */

export type IndividualType = "student" | "guardian" | "staff" | "user";
export type ClassTarget = "students" | "guardians";

export interface IndividualRef {
  type: IndividualType;
  id: number;
  /** UI only (stripped before sending). */
  label?: string;
}

export interface Audience {
  role_ids: number[];
  all_students: boolean;
  all_guardians: boolean;
  class_section_ids: number[];
  class_targets: ClassTarget[];
  individuals: IndividualRef[];
}

export const EMPTY_AUDIENCE: Audience = {
  role_ids: [],
  all_students: false,
  all_guardians: false,
  class_section_ids: [],
  class_targets: ["students", "guardians"],
  individuals: [],
};

export function isAudienceEmpty(a: Audience): boolean {
  return (
    a.role_ids.length === 0 &&
    !a.all_students &&
    !a.all_guardians &&
    (a.class_section_ids.length === 0 || a.class_targets.length === 0) &&
    a.individuals.length === 0
  );
}

/** The API rejects unknown fields: drop UI-only labels. */
export function audienceToApi(a: Audience): Audience {
  return { ...a, individuals: a.individuals.map(({ type, id }) => ({ type, id })) };
}

export interface ClassSectionOption {
  id: number;
  label: string;
  class_id: number;
  class_name: string;
  section_name: string;
}

export interface RoleOption {
  id: number;
  name: string;
}

export interface AudienceSearchResult {
  type: IndividualType;
  id: number;
  name: string;
  description: string | null;
  email: string | null;
  phone: string | null;
}

export interface AudiencePreview {
  total: number;
  with_email: number;
  with_phone: number;
  sample: {
    type: RecipientType;
    ref_id: number | null;
    name: string | null;
    email: string | null;
    phone: string | null;
  }[];
}

/* ---------------------------------- Compose ----------------------------------- */

export interface ComposeRequest {
  channels: SendChannel[];
  subject?: string | null;
  email_body?: string | null;
  sms_body?: string | null;
  audience: Audience;
  /** ISO datetime with offset; null = send now. */
  send_at?: string | null;
}

export interface ComposeResult {
  batch_id: string;
  scheduled_message_id: number | null;
  recipient_count: number;
  queued: number;
  skipped: number;
  failed: number;
}

export const composeFormSchema = z
  .object({
    channels: z.array(z.enum(["email", "sms"])).min(1, "required"),
    subject: z.string().max(255, "too_long"),
    email_body: z.string().max(50000, "too_long"),
    sms_body: z.string().max(2000, "too_long"),
    schedule: z.boolean(),
    /** `yyyy-MM-ddTHH:mm` from <input type="datetime-local"> (local time). */
    send_at: z.string(),
  })
  .superRefine((v, ctx) => {
    if (v.channels.includes("email")) {
      if (!v.subject.trim())
        ctx.addIssue({ code: "custom", path: ["subject"], message: "required" });
      if (!v.email_body.trim() || v.email_body.trim() === "<p></p>")
        ctx.addIssue({ code: "custom", path: ["email_body"], message: "required" });
    }
    if (v.channels.includes("sms") && !v.sms_body.trim())
      ctx.addIssue({ code: "custom", path: ["sms_body"], message: "required" });
    if (v.schedule && !v.send_at)
      ctx.addIssue({ code: "custom", path: ["send_at"], message: "required" });
  });
export type ComposeFormValues = z.infer<typeof composeFormSchema>;

/* --------------------------------- Scheduled ---------------------------------- */

export interface ScheduledMessage {
  id: number;
  channels: SendChannel[];
  subject: string | null;
  email_body: string | null;
  sms_body: string | null;
  audience: Audience;
  send_at: string;
  status: ScheduleStatus;
  batch_id: string;
  recipient_count: number;
  processed_at: string | null;
  error: string | null;
  created_by_id: number | null;
  created_at: string;
}

/** Sortable: send_at, created_at. */
export interface ScheduledListParams extends ListParams {
  status?: ScheduleStatus;
}

/* ------------------------------------ Logs ------------------------------------ */

export interface MessageLog {
  id: number;
  channel: Channel;
  event_key: string | null;
  batch_id: string | null;
  scheduled_message_id: number | null;
  recipient_type: RecipientType;
  recipient_ref_id: number | null;
  recipient_user_id: number | null;
  recipient_name: string | null;
  to_address: string | null;
  subject: string | null;
  body: string;
  html_body: string | null;
  status: MessageStatus;
  provider_message_id: string | null;
  error: string | null;
  attempts: number;
  sent_at: string | null;
  created_by_id: number | null;
  created_at: string;
}

/** Sortable: created_at, sent_at. `date_to` is exclusive. */
export interface MessageLogListParams extends ListParams {
  channel?: Channel;
  status?: MessageStatus;
  event_key?: string;
  batch_id?: string;
  scheduled_message_id?: number;
  date_from?: string;
  date_to?: string;
}

export interface ResendResult {
  requeued: number;
  ignored: number;
}

/* ----------------------------- Login credentials ------------------------------ */

export interface CredentialUser {
  user_id: number;
  username: string;
  full_name: string;
  user_type: "staff" | "student" | "parent";
  email: string | null;
  phone: string | null;
  last_login_at: string | null;
}

export interface CredentialUserListParams extends ListParams {
  user_type?: "staff" | "student" | "parent";
}

export interface LoginCredentialsResult {
  users: number;
  queued: number;
  skipped: number;
  failed: number;
}

/* ------------------------------- Notifications -------------------------------- */

export interface AppNotification {
  id: number;
  title: string;
  body: string | null;
  link: string | null;
  event_key: string | null;
  read_at: string | null;
  created_at: string;
}

/* ---------------------------------- Notices ----------------------------------- */

export type NoticeState = "active" | "upcoming" | "expired";

export interface NoticeAttachment {
  file_id: number;
  name: string;
  content_type: string;
  size_bytes: number;
  url: string;
}

export interface Notice {
  id: number;
  title: string;
  /** Sanitised server-side (allowlist), safe to render. */
  body_html: string;
  audience_all_staff: boolean;
  audience_role_ids: number[];
  audience_students: boolean;
  audience_parents: boolean;
  publish_date: string;
  expiry_date: string | null;
  send_notification: boolean;
  notified_at: string | null;
  state: NoticeState;
  attachments: NoticeAttachment[];
  created_by_id: number | null;
  created_by_name: string | null;
  read_count: number | null;
  is_read: boolean | null;
  created_at: string;
  updated_at: string;
}

/** Sortable: publish_date, title, created_at. */
export interface NoticeListParams extends ListParams {
  state?: NoticeState;
}

export const noticeFormSchema = z
  .object({
    title: z.string().trim().min(2, "min_2").max(255, "too_long"),
    body_html: z.string().refine((v) => v.replace(/<[^>]*>/g, "").trim().length > 0, "required"),
    audience_all_staff: z.boolean(),
    audience_role_ids: z.array(z.number()),
    audience_students: z.boolean(),
    audience_parents: z.boolean(),
    publish_date: z.string().min(1, "required"),
    expiry_date: z.string().nullable(),
    send_notification: z.boolean(),
  })
  .superRefine((v, ctx) => {
    if (
      !v.audience_all_staff &&
      v.audience_role_ids.length === 0 &&
      !v.audience_students &&
      !v.audience_parents
    )
      ctx.addIssue({ code: "custom", path: ["audience_all_staff"], message: "required" });
    if (v.expiry_date && v.publish_date && v.expiry_date < v.publish_date)
      ctx.addIssue({ code: "custom", path: ["expiry_date"], message: "end_before_start" });
  });
export type NoticeFormValues = z.infer<typeof noticeFormSchema>;

export interface NoticeBody extends NoticeFormValues {
  attachment_file_ids: number[];
}

/** SMS segment count (GSM-7 approximation, same rule as the backend preview). */
export function smsSegments(text: string): number {
  if (!text) return 0;
  if (text.length <= 160) return 1;
  return Math.ceil(text.length / 153);
}
