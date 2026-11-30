import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/** Mirrors apps/backend/app/modules/student_cv/schemas.py. */

export const CV_SECTIONS = [
  "objective",
  "education",
  "experience",
  "skills",
  "achievements",
  "languages",
  "hobbies",
  "references",
] as const;
export type CvSection = (typeof CV_SECTIONS)[number];

export interface CvSettings {
  sections: CvSection[];
  show_photo: boolean;
  show_contact: boolean;
  show_guardian: boolean;
  portal_edit: boolean;
  portal_download: boolean;
}

export interface CvEducation {
  course: string;
  institution: string | null;
  year: string | null;
  detail: string | null;
}
export interface CvExperience {
  organisation: string;
  role: string | null;
  period: string | null;
  location: string | null;
  detail: string | null;
}
export interface CvSkill {
  name: string;
  detail: string | null;
}
export interface CvAchievement {
  title: string;
  year: string | null;
  detail: string | null;
}
export interface CvLanguage {
  language: string;
  proficiency: string | null;
}
export interface CvReference {
  name: string;
  relation: string | null;
  profession: string | null;
  contact: string | null;
}

export interface CvData {
  objective: string | null;
  education: CvEducation[];
  experience: CvExperience[];
  skills: CvSkill[];
  achievements: CvAchievement[];
  languages: CvLanguage[];
  hobbies: string[];
  references: CvReference[];
}

export interface CvStudentBrief {
  id: number;
  admission_no: string;
  full_name: string;
  class_section_label: string | null;
  roll_no: string | null;
  photo_url: string | null;
}

export interface Cv extends CvData {
  student: CvStudentBrief;
  exists: boolean;
  updated_at: string | null;
}

export interface CvStudentListItem {
  student_id: number;
  admission_no: string;
  full_name: string;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  has_cv: boolean;
  cv_updated_at: string | null;
}

/** Sortable (backend whitelist): name, admission_no, roll_no, cv_updated_at. */
export interface CvStudentListParams extends ListParams {
  class_section_id?: number;
  has_cv?: boolean;
}

export interface PortalCv {
  cv: Cv;
  sections: CvSection[];
  can_edit: boolean;
  can_download: boolean;
}

export const MAX_ITEMS = 20;
const opt = (max: number) => z.string().trim().max(max, "too_long");
const req = (max: number) => z.string().trim().min(1, "required").max(max, "too_long");

export const cvFormSchema = z.object({
  objective: opt(2000),
  education: z
    .array(z.object({ course: req(150), institution: opt(200), year: opt(20), detail: opt(1000) }))
    .max(MAX_ITEMS),
  experience: z
    .array(
      z.object({
        organisation: req(200),
        role: opt(150),
        period: opt(50),
        location: opt(150),
        detail: opt(1000),
      }),
    )
    .max(MAX_ITEMS),
  skills: z.array(z.object({ name: req(100), detail: opt(500) })).max(MAX_ITEMS),
  achievements: z
    .array(z.object({ title: req(200), year: opt(20), detail: opt(1000) }))
    .max(MAX_ITEMS),
  languages: z.array(z.object({ language: req(50), proficiency: opt(50) })).max(MAX_ITEMS),
  hobbies: z.array(z.object({ value: req(100) })).max(MAX_ITEMS),
  references: z
    .array(
      z.object({ name: req(150), relation: opt(100), profession: opt(150), contact: opt(150) }),
    )
    .max(MAX_ITEMS),
});
export type CvFormValues = z.infer<typeof cvFormSchema>;

type Nullable<T> = { [K in keyof T]: T[K] extends string | null ? string : T[K] };
const blanks = <T extends object>(row: T): Nullable<T> =>
  Object.fromEntries(Object.entries(row).map(([k, v]) => [k, v ?? ""])) as Nullable<T>;
const nulls = <T extends object>(row: T) =>
  Object.fromEntries(
    Object.entries(row).map(([k, v]) => [k, typeof v === "string" && v.trim() === "" ? null : v]),
  );

export const EMPTY_CV_FORM: CvFormValues = {
  objective: "",
  education: [],
  experience: [],
  skills: [],
  achievements: [],
  languages: [],
  hobbies: [],
  references: [],
};

export function cvToForm(cv: CvData): CvFormValues {
  return {
    objective: cv.objective ?? "",
    education: cv.education.map(blanks),
    experience: cv.experience.map(blanks),
    skills: cv.skills.map(blanks),
    achievements: cv.achievements.map(blanks),
    languages: cv.languages.map(blanks),
    hobbies: cv.hobbies.map((value) => ({ value })),
    references: cv.references.map(blanks),
  };
}

export function cvFormToBody(values: CvFormValues): CvData {
  return {
    objective: values.objective.trim() || null,
    education: values.education.map(nulls) as unknown as CvEducation[],
    experience: values.experience.map(nulls) as unknown as CvExperience[],
    skills: values.skills.map(nulls) as unknown as CvSkill[],
    achievements: values.achievements.map(nulls) as unknown as CvAchievement[],
    languages: values.languages.map(nulls) as unknown as CvLanguage[],
    hobbies: values.hobbies.map((h) => h.value.trim()),
    references: values.references.map(nulls) as unknown as CvReference[],
  };
}
