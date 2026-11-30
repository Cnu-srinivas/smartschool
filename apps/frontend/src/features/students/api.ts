import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  BulkResult,
  Credential,
  DocumentItem,
  EnrollmentInfo,
  Guardian,
  ImportReport,
  Lookup,
  PromotionAction,
  PromotionPreview,
  PromotionResult,
  PromotionScope,
  Student,
  StudentCreated,
  StudentListItem,
  StudentListParams,
  StudentSettings,
  TimelineItem,
  ChildBrief,
} from "./schemas";

export type LookupKind = "student-categories" | "student-houses" | "disable-reasons";

export const studentKeys = {
  all: ["students"] as const,
  lists: () => [...studentKeys.all, "list"] as const,
  list: (p: StudentListParams) => [...studentKeys.lists(), p] as const,
  detail: (id: number) => [...studentKeys.all, "detail", id] as const,
  sub: (id: number, part: string) => [...studentKeys.all, "detail", id, part] as const,
  settings: () => [...studentKeys.all, "settings"] as const,
  lookups: (kind: LookupKind, p?: object) => [...studentKeys.all, "lookup", kind, p ?? {}] as const,
  guardians: (p: ListParams) => [...studentKeys.all, "guardians", p] as const,
};

export const studentsApi = {
  list: (p: StudentListParams) => api.get<Page<StudentListItem>>("/students", { query: { ...p } }),
  get: (id: number) => api.get<Student>(`/students/${id}`),
  create: (body: Record<string, unknown>) => api.post<StudentCreated>("/students", body),
  update: (id: number, body: Record<string, unknown>) =>
    api.patch<Student>(`/students/${id}`, body),
  remove: (id: number) => api.delete(`/students/${id}`),
  disable: (id: number, body: { disable_reason_id: number | null; note: string | null }) =>
    api.post<Student>(`/students/${id}/disable`, body),
  enable: (id: number) => api.post<Student>(`/students/${id}/enable`),
  bulkDelete: (ids: number[]) =>
    api.post<BulkResult>("/students/bulk/delete", { student_ids: ids }),
  bulkDisable: (body: {
    student_ids: number[];
    disable_reason_id: number | null;
    note: string | null;
  }) => api.post<BulkResult>("/students/bulk/disable", body),
  uploadPhoto: (id: number, file: File) => api.upload<Student>(`/students/${id}/photo`, file),
  removePhoto: (id: number) => api.delete<Student>(`/students/${id}/photo`),
  linkGuardian: (id: number, guardianId: number) =>
    api.put<Student>(`/students/${id}/guardian`, { guardian_id: guardianId }),
  separateGuardian: (id: number) => api.post<Student>(`/students/${id}/guardian/separate`),
  updateGuardian: (id: number, body: Record<string, unknown>) =>
    api.patch<Guardian>(`/guardians/${id}`, body),
  siblings: (id: number) => api.get<ChildBrief[]>(`/students/${id}/siblings`),
  createLogins: (id: number, body: { student: boolean; parent: boolean; send_email: boolean }) =>
    api.post<{ credentials: Credential[] }>(`/students/${id}/logins`, body),
  resetPassword: (id: number, body: { target: "student" | "parent"; send_email: boolean }) =>
    api.post<Credential>(`/students/${id}/logins/reset-password`, body),
  enrollments: (id: number) => api.get<EnrollmentInfo[]>(`/students/${id}/enrollments`),
  createEnrollment: (body: {
    student_id: number;
    class_section_id: number;
    roll_no: string | null;
  }) => api.post<EnrollmentInfo>("/enrollments", body),
  updateEnrollment: (id: number, body: Record<string, unknown>) =>
    api.patch<EnrollmentInfo>(`/enrollments/${id}`, body),
  deleteEnrollment: (id: number) => api.delete(`/enrollments/${id}`),
  documents: (id: number) => api.get<DocumentItem[]>(`/students/${id}/documents`),
  addDocument: (id: number, file: File, title: string) =>
    api.upload<DocumentItem>(`/students/${id}/documents`, file, { fields: { title } }),
  deleteDocument: (id: number, docId: number) => api.delete(`/students/${id}/documents/${docId}`),
  timeline: (id: number) => api.get<TimelineItem[]>(`/students/${id}/timeline`),
  addTimeline: (id: number, form: FormData) =>
    api.post<TimelineItem>(`/students/${id}/timeline`, form),
  updateTimeline: (id: number, entryId: number, body: Record<string, unknown>) =>
    api.patch<TimelineItem>(`/students/${id}/timeline/${entryId}`, body),
  deleteTimeline: (id: number, entryId: number) =>
    api.delete(`/students/${id}/timeline/${entryId}`),
  settings: () => api.get<StudentSettings>("/students/settings"),
  updateSettings: (body: Partial<StudentSettings>) =>
    api.put<StudentSettings>("/students/settings", body),
  lookups: (kind: LookupKind, p: ListParams & { is_active?: boolean }) =>
    api.get<Page<Lookup>>(`/${kind}`, { query: { ...p } }),
  createLookup: (kind: LookupKind, body: Record<string, unknown>) =>
    api.post<Lookup>(`/${kind}`, body),
  updateLookup: (kind: LookupKind, id: number, body: Record<string, unknown>) =>
    api.patch<Lookup>(`/${kind}/${id}`, body),
  deleteLookup: (kind: LookupKind, id: number) => api.delete(`/${kind}/${id}`),
  guardians: (p: ListParams) => api.get<Page<Guardian>>("/guardians", { query: { ...p } }),
  importTemplate: () => api.download("/students/import/template", "student-import-template.csv"),
  importFile: (
    mode: "validate" | "commit",
    file: File,
    fields: { class_section_id: number; all_or_nothing: boolean; create_logins: boolean },
  ) =>
    api.upload<ImportReport>(
      mode === "validate" ? "/students/import/validate" : "/students/import",
      file,
      {
        fields: {
          class_section_id: String(fields.class_section_id),
          all_or_nothing: String(fields.all_or_nothing),
          create_logins: String(fields.create_logins),
        },
      },
    ),
  promotionPreview: (scope: PromotionScope) =>
    api.post<PromotionPreview>("/enrollments/promote/preview", scope),
  promote: (
    body: PromotionScope & {
      students: { student_id: number; action: PromotionAction; roll_no: string | null }[];
    },
  ) => api.post<PromotionResult>("/enrollments/promote", body),
};

export function useStudents(p: StudentListParams) {
  return useQuery({
    queryKey: studentKeys.list(p),
    queryFn: () => studentsApi.list(p),
    placeholderData: keepPreviousData,
  });
}

export function useStudent(id: number) {
  return useQuery({ queryKey: studentKeys.detail(id), queryFn: () => studentsApi.get(id) });
}

export function useStudentPart<T>(
  id: number,
  part: string,
  fn: (id: number) => Promise<T>,
  enabled = true,
) {
  return useQuery({ queryKey: studentKeys.sub(id, part), queryFn: () => fn(id), enabled });
}

export function useStudentSettings(enabled = true) {
  return useQuery({ queryKey: studentKeys.settings(), queryFn: studentsApi.settings, enabled });
}

export function useLookups(kind: LookupKind, p: ListParams & { is_active?: boolean }) {
  return useQuery({
    queryKey: studentKeys.lookups(kind, p),
    queryFn: () => studentsApi.lookups(kind, p),
    placeholderData: keepPreviousData,
  });
}

/** Active options for selects (max 200). */
export function useLookupOptions(kind: LookupKind, enabled = true) {
  const p = { page: 1, size: 200, is_active: true };
  return useQuery({
    queryKey: studentKeys.lookups(kind, p),
    queryFn: () => studentsApi.lookups(kind, p),
    select: (page) => page.items.map((l) => ({ value: String(l.id), label: l.name })),
    staleTime: 60_000,
    enabled,
  });
}

/** Mutation that refreshes every student query on success. */
export function useStudentMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: studentKeys.all }),
  });
}
