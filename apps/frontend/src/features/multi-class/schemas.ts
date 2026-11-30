import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/multi_class/schemas.py */

export interface MultiClassSectionRef {
  /** multi_class_enrollments.id */
  id: number;
  class_section_id: number;
  class_section_label: string;
  note: string | null;
  created_at: string;
}

export interface MultiClassPrimary {
  enrollment_id: number;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  status: string;
}

export interface MultiClassStudent {
  student_id: number;
  admission_no: string;
  full_name: string;
  is_active: boolean;
  primary: MultiClassPrimary | null;
  extra: MultiClassSectionRef[];
}

export interface MultiClassSetResult extends MultiClassStudent {
  added: number;
  removed: number;
}

export interface MultiClassEnrollment {
  id: number;
  student_id: number;
  academic_year_id: number;
  class_section_id: number;
  class_section_label: string;
  note: string | null;
  created_at: string;
}

/** Sortable: admission_no, first_name, roll_no. */
export interface MultiClassListParams extends ListParams {
  class_section_id?: number;
  only_multi_class?: boolean;
}

/** Class-sections a student may add: not the primary one and not already added. */
export function canAddSection(student: MultiClassStudent, classSectionId: number): boolean {
  return (
    student.primary?.class_section_id !== classSectionId &&
    !student.extra.some((x) => x.class_section_id === classSectionId)
  );
}
