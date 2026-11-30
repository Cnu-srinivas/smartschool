import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/academic_years/schemas.py */

export interface AcademicYear {
  id: number;
  name: string;
  start_date: string; // ISO date
  end_date: string; // ISO date
  is_active: boolean;
  is_current: boolean;
}

export interface AcademicYearListParams extends ListParams {
  is_active?: boolean;
}

/** Sortable: name, start_date, end_date. */
export const ACADEMIC_YEAR_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 /_-]{1,19}$/;

export const academicYearFormSchema = z
  .object({
    name: z.string().trim().regex(ACADEMIC_YEAR_NAME_RE, "academic_year_name"),
    start_date: z.string().min(1, "required"),
    end_date: z.string().min(1, "required"),
    is_active: z.boolean(),
  })
  .refine((v) => !v.start_date || !v.end_date || v.end_date > v.start_date, {
    path: ["end_date"],
    message: "end_before_start",
  });

export type AcademicYearFormValues = z.infer<typeof academicYearFormSchema>;
/** POST /academic-years and PATCH /academic-years/{id} body. */
export type AcademicYearInput = AcademicYearFormValues;
