import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/teacher_ratings/schemas.py */

export type TeacherRatingStatus = "pending" | "approved" | "hidden";
export type TeacherRaterType = "student" | "parent";
export const TEACHER_RATING_STATUSES: readonly TeacherRatingStatus[] = [
  "pending",
  "approved",
  "hidden",
];

export interface TeacherRatingMine {
  id: number;
  rating: number;
  comment: string | null;
  status: TeacherRatingStatus;
  created_at: string;
}

export interface TeacherRatingTeacher {
  staff_id: number;
  full_name: string;
  designation: string | null;
  is_class_teacher: boolean;
  subjects: string[];
  my_rating: TeacherRatingMine | null;
}

export interface TeacherRatingPortalList {
  academic_year_id: number;
  teachers: TeacherRatingTeacher[];
}

export interface TeacherRating {
  id: number;
  staff_id: number;
  staff_name: string;
  academic_year_id: number;
  rater_type: TeacherRaterType;
  rater_name: string;
  student_id: number;
  student_name: string;
  rating: number;
  comment: string | null;
  status: TeacherRatingStatus;
  moderated_by: string | null;
  moderated_at: string | null;
  created_at: string;
}

export interface TeacherRatingSummary {
  staff_id: number;
  staff_name: string;
  employee_id: string;
  approved_count: number;
  /** Decimal string, 2 places (approved ratings only). */
  average: string | null;
  pending_count: number;
  hidden_count: number;
  distribution: Record<string, number>;
}

/** Sortable: created_at, rating, status. */
export interface TeacherRatingListParams extends ListParams {
  staff_id?: number;
  status?: TeacherRatingStatus;
}

export const ratingFormSchema = z.object({
  rating: z.number({ error: "required" }).int().min(1, "required").max(5),
  comment: z.string().trim().max(1000, "too_long"),
});
export type RatingFormValues = z.infer<typeof ratingFormSchema>;
