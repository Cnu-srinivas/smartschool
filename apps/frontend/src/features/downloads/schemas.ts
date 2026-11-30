import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/downloads/schemas.py */

export type ShareState = "upcoming" | "active" | "expired";
export type AudienceKind = "all_students" | "all_parents" | "role" | "class_section" | "student";
export type VideoProvider = "youtube" | "vimeo";

export interface ContentType {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  contents_count: number;
  created_at: string;
  updated_at: string;
}

export interface DownloadFile {
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
}

export interface Content {
  id: number;
  title: string;
  content_type: { id: number; name: string };
  description: string | null;
  kind: "file" | "link";
  file: DownloadFile | null;
  external_url: string | null;
  uploaded_by_name: string | null;
  shares_count: number;
  created_at: string;
}

/** Sortable: title, created_at, id. */
export interface ContentListParams extends ListParams {
  content_type_id?: number;
  kind?: "file" | "link";
}

export interface AudienceInput {
  kind: AudienceKind;
  role_id?: number | null;
  class_section_id?: number | null;
  student_id?: number | null;
}

export interface Audience extends Required<AudienceInput> {
  label: string;
}

export interface Share {
  id: number;
  title: string;
  /** Sanitised HTML. */
  description: string | null;
  share_date: string;
  valid_until: string | null;
  state: ShareState;
  contents: Content[];
  audiences: Audience[];
  public_link_active: boolean;
  public_expires_at: string | null;
  created_by_name: string | null;
  created_at: string;
}

/** Sortable: title, share_date, valid_until, created_at, id. */
export interface ShareListParams extends ListParams {
  state?: ShareState;
}

export interface PublicLink {
  url: string;
  token: string;
  expires_at: string;
}

export interface RoleOption {
  id: number;
  name: string;
}

export interface StudentOption {
  id: number;
  full_name: string;
  admission_no: string;
  class_section_label: string | null;
}

export interface SharedContent {
  id: number;
  title: string;
  content_type_name: string;
  description: string | null;
  kind: "file" | "link";
  file_name: string | null;
  mime_type: string | null;
  size_bytes: number | null;
  external_url: string | null;
}

export interface SharedItem {
  id: number;
  title: string;
  description: string | null;
  share_date: string;
  valid_until: string | null;
  contents: SharedContent[];
}

export interface PublicShare extends SharedItem {
  expires_at: string;
}

export interface Video {
  id: number;
  title: string;
  provider: VideoProvider;
  video_id: string;
  video_url: string;
  embed_url: string;
  thumbnail_url: string | null;
  description: string | null;
  class_sections: { id: number; label: string }[];
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface VideoListParams extends ListParams {
  class_section_id?: number;
  provider?: VideoProvider;
}

export interface PortalVideo {
  id: number;
  title: string;
  provider: VideoProvider;
  video_url: string;
  embed_url: string;
  thumbnail_url: string | null;
  description: string | null;
  created_at: string;
}

/* ------------------------------------ Forms ------------------------------------ */

export const contentTypeFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: z.string().trim().max(1000, "too_long"),
  is_active: z.boolean(),
});
export type ContentTypeFormValues = z.infer<typeof contentTypeFormSchema>;

/** `invalidUrl` is an already translated message (no shared validation key exists). */
export function buildContentFormSchema(invalidUrl: string) {
  return z
    .object({
      title: z.string().trim().min(1, "required").max(200, "too_long"),
      content_type_id: z.number({ error: "required" }).int().positive("required"),
      description: z.string().trim().max(2000, "too_long"),
      kind: z.enum(["file", "link"]),
      external_url: z.string().trim().max(500, "too_long"),
    })
    .refine((v) => v.kind === "file" || /^https?:\/\/\S+$/i.test(v.external_url), {
      path: ["external_url"],
      message: invalidUrl,
    });
}
export type ContentFormValues = z.infer<ReturnType<typeof buildContentFormSchema>>;

export const shareFormSchema = z
  .object({
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    description: z.string(),
    share_date: z.string().min(1, "required"),
    valid_until: z.string(),
  })
  .refine((v) => !v.valid_until || v.valid_until >= v.share_date, {
    path: ["valid_until"],
    message: "end_before_start",
  });
export type ShareFormValues = z.infer<typeof shareFormSchema>;

/** YouTube / Vimeo only (the server re-validates and derives the embed URL). */
export const VIDEO_URL_RE =
  /^(https?:\/\/)?((www\.|m\.)?youtube\.com|youtu\.be|(www\.)?youtube-nocookie\.com|(www\.|player\.)?vimeo\.com)\/\S+$/i;

/** `invalidVideoUrl` is an already translated message. */
export function buildVideoFormSchema(invalidVideoUrl: string) {
  return z.object({
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    video_url: z
      .string()
      .trim()
      .min(1, "required")
      .max(500, "too_long")
      .refine((v) => VIDEO_URL_RE.test(v), invalidVideoUrl),
    description: z.string(),
    class_section_ids: z.array(z.number()).min(1, "required"),
  });
}
export type VideoFormValues = z.infer<ReturnType<typeof buildVideoFormSchema>>;

/** Unique key of an audience entry (dedupes the builder list). */
export function audienceKey(a: AudienceInput): string {
  return `${a.kind}:${a.role_id ?? ""}:${a.class_section_id ?? ""}:${a.student_id ?? ""}`;
}
