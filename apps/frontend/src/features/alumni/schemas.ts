import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/** Mirrors apps/backend/app/modules/alumni/schemas.py. */

export type AlumniStatus = "alumni" | "left";

export interface AlumniProfile {
  current_email: string | null;
  current_phone: string | null;
  occupation: string | null;
  organisation: string | null;
  address: string | null;
  notes: string | null;
  photo_file_id: number | null;
  photo_url: string | null;
  updated_at: string;
}

export interface Alumnus {
  student_id: number;
  admission_no: string;
  full_name: string;
  gender: "male" | "female" | "other" | null;
  status: AlumniStatus;
  left_on: string | null;
  pass_out_year_id: number;
  pass_out_year: string;
  class_id: number;
  class_name: string;
  section_name: string;
  class_section_id: number;
  class_section_label: string;
  student_email: string | null;
  student_phone: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  profile: AlumniProfile | null;
}

/** Sortable (backend whitelist): name, admission_no, pass_out_year, class_name. */
export interface AlumniListParams extends ListParams {
  pass_out_year_id?: number;
  class_id?: number;
  class_section_id?: number;
  status?: AlumniStatus;
}

export interface AlumniOption {
  id: number;
  name: string;
}

export interface AlumniFilters {
  pass_out_years: AlumniOption[];
  classes: AlumniOption[];
}

const optionalText = (max: number) => z.string().trim().max(max, "too_long");

export const alumniProfileFormSchema = z.object({
  current_email: z
    .string()
    .trim()
    .max(255, "too_long")
    .refine((v) => v === "" || z.email().safeParse(v).success, "invalid_email"),
  current_phone: z
    .string()
    .trim()
    .max(30, "too_long")
    .regex(/^[0-9+()\-. ]*$/, "invalid_phone"),
  occupation: optionalText(150),
  organisation: optionalText(200),
  address: optionalText(1000),
  notes: optionalText(2000),
});
export type AlumniProfileFormValues = z.infer<typeof alumniProfileFormSchema>;

export function profileToForm(profile: AlumniProfile | null): AlumniProfileFormValues {
  return {
    current_email: profile?.current_email ?? "",
    current_phone: profile?.current_phone ?? "",
    occupation: profile?.occupation ?? "",
    organisation: profile?.organisation ?? "",
    address: profile?.address ?? "",
    notes: profile?.notes ?? "",
  };
}

/** Empty strings clear the field (null on the server). */
export function profileFormToBody(values: AlumniProfileFormValues) {
  return Object.fromEntries(
    Object.entries(values).map(([k, v]) => [k, v.trim() === "" ? null : v.trim()]),
  );
}

/* --------------------------------- Events ----------------------------------- */

export interface AlumniEventPhoto {
  id: number;
  file_id: number;
  caption: string | null;
  url: string;
}

export interface AlumniEvent {
  id: number;
  title: string;
  event_date: string;
  end_date: string | null;
  venue: string | null;
  description_html: string;
  pass_out_year_id: number | null;
  pass_out_year: string | null;
  class_id: number | null;
  class_name: string | null;
  audience: "all" | "filtered";
  is_active: boolean;
  notified_at: string | null;
  notification_round: number;
  photos: AlumniEventPhoto[];
  created_at: string;
  updated_at: string;
}

/** Sortable: event_date, title, created_at. */
export interface AlumniEventListParams extends ListParams {
  when?: "upcoming" | "past";
}

export interface AlumniNotifyResult {
  recipients: number;
  queued: number;
  skipped: number;
  failed: number;
  duplicates: number;
  channels: string[];
}

export const alumniEventFormSchema = z
  .object({
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    event_date: z.string().min(1, "required"),
    end_date: z.string().nullable(),
    venue: optionalText(200),
    description_html: z.string().max(50_000, "too_long"),
    // 0 = "all" in the select; sent as null.
    pass_out_year_id: z.number().int().nonnegative().nullable(),
    class_id: z.number().int().nonnegative().nullable(),
    is_active: z.boolean(),
  })
  .refine((v) => !v.end_date || v.end_date >= v.event_date, {
    path: ["end_date"],
    message: "end_before_start",
  });
export type AlumniEventFormValues = z.infer<typeof alumniEventFormSchema>;

export const EMPTY_EVENT: AlumniEventFormValues = {
  title: "",
  event_date: "",
  end_date: null,
  venue: "",
  description_html: "",
  pass_out_year_id: null,
  class_id: null,
  is_active: true,
};

export function eventToForm(e: AlumniEvent): AlumniEventFormValues {
  return {
    title: e.title,
    event_date: e.event_date,
    end_date: e.end_date,
    venue: e.venue ?? "",
    description_html: e.description_html,
    pass_out_year_id: e.pass_out_year_id,
    class_id: e.class_id,
    is_active: e.is_active,
  };
}

export function eventFormToBody(values: AlumniEventFormValues) {
  return { ...values, venue: values.venue.trim() || null, end_date: values.end_date || null };
}
