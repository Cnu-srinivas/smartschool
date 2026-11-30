import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { StaffOption } from "@/features/academics/schemas";
import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  DailyAssignment,
  DailyAssignmentListParams,
  Homework,
  HomeworkEvaluationReport,
  HomeworkEvaluationResult,
  HomeworkEvaluationSave,
  HomeworkFile,
  HomeworkListParams,
  HomeworkReportParams,
  HomeworkRosterRow,
  HomeworkStudentReport,
  HomeworkSubjectOption,
  PortalHomework,
  PortalHomeworkListParams,
  StudentHomeworkState,
} from "./schemas";

export const homeworkKeys = {
  all: ["homework"] as const,
  lists: () => [...homeworkKeys.all, "list"] as const,
  list: (p: HomeworkListParams) => [...homeworkKeys.lists(), p] as const,
  detail: (id: number) => [...homeworkKeys.all, "detail", id] as const,
  roster: (id: number, p: object) => [...homeworkKeys.all, "roster", id, p] as const,
  subjects: (csId: number) => [...homeworkKeys.all, "subjects", csId] as const,
  daily: (p: DailyAssignmentListParams) => [...homeworkKeys.all, "daily", p] as const,
  report: (p: HomeworkReportParams) => [...homeworkKeys.all, "report", p] as const,
  studentReport: (id: number) => [...homeworkKeys.all, "report", "homework", id] as const,
  portal: (studentId: number) => [...homeworkKeys.all, "portal", studentId] as const,
  portalList: (studentId: number, p: PortalHomeworkListParams) =>
    [...homeworkKeys.portal(studentId), "list", p] as const,
  portalDetail: (studentId: number, id: number) =>
    [...homeworkKeys.portal(studentId), "detail", id] as const,
  portalDaily: (studentId: number, p: ListParams) =>
    [...homeworkKeys.portal(studentId), "daily", p] as const,
  portalSubjects: (studentId: number) => [...homeworkKeys.portal(studentId), "subjects"] as const,
};

export interface HomeworkBody {
  class_section_id: number;
  subject_id: number;
  staff_id: number | null;
  title: string;
  description: string;
  assign_date: string;
  due_date: string;
  max_marks: string | null;
  allow_resubmission: boolean;
  allow_late_submission: boolean;
  attachment_file_ids: number[];
}

export interface PortalDailyBody {
  subject_id: number;
  title: string;
  description: string | null;
  assignment_date: string | null;
  attachment_file_id: number | null;
}

const portalBase = (studentId: number) => `/portal/students/${studentId}`;

export const homeworkApi = {
  list: (p: HomeworkListParams) => api.get<Page<Homework>>("/homework", { query: { ...p } }),
  get: (id: number) => api.get<Homework>(`/homework/${id}`),
  create: (body: HomeworkBody) => api.post<Homework>("/homework", body),
  update: (id: number, body: Partial<HomeworkBody>) => api.patch<Homework>(`/homework/${id}`, body),
  remove: (id: number) => api.delete(`/homework/${id}`),
  upload: (file: File) => api.upload<HomeworkFile>("/homework/attachments", file),
  subjectOptions: (classSectionId: number) =>
    api.get<HomeworkSubjectOption[]>("/homework/subject-options", {
      query: { class_section_id: classSectionId },
    }),
  staffOptions: (q: string) =>
    api.get<Page<StaffOption>>("/homework/staff-options", { query: { q, size: 20 } }),
  downloadAttachment: (id: number, file: HomeworkFile) =>
    api.download(`/homework/${id}/attachments/${file.file_id}`, file.original_name),
  roster: (id: number, p: ListParams & { state?: StudentHomeworkState }) =>
    api.get<Page<HomeworkRosterRow>>(`/homework/${id}/submissions`, { query: { ...p } }),
  downloadSubmissionFile: (id: number, submissionId: number, file: HomeworkFile) =>
    api.download(
      `/homework/${id}/submissions/${submissionId}/files/${file.file_id}`,
      file.original_name,
    ),
  saveEvaluations: (id: number, body: HomeworkEvaluationSave) =>
    api.put<HomeworkEvaluationResult>(`/homework/${id}/evaluations`, body),

  daily: (p: DailyAssignmentListParams) =>
    api.get<Page<DailyAssignment>>("/daily-assignments", { query: { ...p } }),
  evaluateDaily: (id: number, remark: string) =>
    api.put<DailyAssignment>(`/daily-assignments/${id}/evaluation`, { remark }),
  downloadDailyAttachment: (row: DailyAssignment) =>
    api.download(
      `/daily-assignments/${row.id}/attachment`,
      row.attachment?.original_name ?? "attachment",
    ),

  report: (p: HomeworkReportParams) =>
    api.get<HomeworkEvaluationReport>("/homework/reports/evaluation", { query: { ...p } }),
  reportCsv: (p: HomeworkReportParams) =>
    api.download("/homework/reports/evaluation", "homework-evaluation-report.csv", {
      query: { ...p, format: "csv" },
    }),
  studentReport: (id: number) =>
    api.get<HomeworkStudentReport>(`/homework/reports/evaluation/${id}`),
  studentReportCsv: (id: number) =>
    api.download(`/homework/reports/evaluation/${id}`, `homework-${id}-evaluation.csv`, {
      query: { format: "csv" },
    }),

  portalList: (studentId: number, p: PortalHomeworkListParams) =>
    api.get<Page<PortalHomework>>(`${portalBase(studentId)}/homework`, { query: { ...p } }),
  portalGet: (studentId: number, id: number) =>
    api.get<PortalHomework>(`${portalBase(studentId)}/homework/${id}`),
  portalSubmit: (studentId: number, id: number, body: { message: string; file_ids: number[] }) =>
    api.put<PortalHomework>(`${portalBase(studentId)}/homework/${id}/submission`, body),
  portalDownloadAttachment: (studentId: number, id: number, file: HomeworkFile) =>
    api.download(
      `${portalBase(studentId)}/homework/${id}/attachments/${file.file_id}`,
      file.original_name,
    ),
  portalDownloadSubmissionFile: (studentId: number, id: number, file: HomeworkFile) =>
    api.download(
      `${portalBase(studentId)}/homework/${id}/submission/files/${file.file_id}`,
      file.original_name,
    ),
  portalSubjects: (studentId: number) =>
    api.get<HomeworkSubjectOption[]>(`${portalBase(studentId)}/homework-subjects`),
  portalDaily: (studentId: number, p: ListParams) =>
    api.get<Page<DailyAssignment>>(`${portalBase(studentId)}/daily-assignments`, {
      query: { ...p },
    }),
  portalCreateDaily: (studentId: number, body: PortalDailyBody) =>
    api.post<DailyAssignment>(`${portalBase(studentId)}/daily-assignments`, body),
  portalUpdateDaily: (studentId: number, id: number, body: Partial<PortalDailyBody>) =>
    api.patch<DailyAssignment>(`${portalBase(studentId)}/daily-assignments/${id}`, body),
  portalDeleteDaily: (studentId: number, id: number) =>
    api.delete(`${portalBase(studentId)}/daily-assignments/${id}`),
  portalDownloadDaily: (studentId: number, row: DailyAssignment) =>
    api.download(
      `${portalBase(studentId)}/daily-assignments/${row.id}/attachment`,
      row.attachment?.original_name ?? "attachment",
    ),
};

/* ------------------------------------ Staff hooks ---------------------------------- */

export function useHomeworkList(p: HomeworkListParams) {
  return useQuery({
    queryKey: homeworkKeys.list(p),
    queryFn: () => homeworkApi.list(p),
    placeholderData: keepPreviousData,
  });
}

export function useHomework(id: number | null) {
  return useQuery({
    queryKey: homeworkKeys.detail(id ?? 0),
    queryFn: () => homeworkApi.get(id ?? 0),
    enabled: id !== null,
  });
}

export function useHomeworkSubjects(classSectionId: number | null | undefined) {
  return useQuery({
    queryKey: homeworkKeys.subjects(classSectionId ?? 0),
    queryFn: () => homeworkApi.subjectOptions(classSectionId ?? 0),
    enabled: Boolean(classSectionId),
    staleTime: 60_000,
  });
}

export function useHomeworkRoster(id: number | null, state?: StudentHomeworkState) {
  const params = { page: 1, size: 200, ...(state ? { state } : {}) };
  return useQuery({
    queryKey: homeworkKeys.roster(id ?? 0, params),
    queryFn: () => homeworkApi.roster(id ?? 0, params),
    enabled: id !== null,
  });
}

export function useDailyAssignments(p: DailyAssignmentListParams) {
  return useQuery({
    queryKey: homeworkKeys.daily(p),
    queryFn: () => homeworkApi.daily(p),
    placeholderData: keepPreviousData,
  });
}

export function useHomeworkReport(p: HomeworkReportParams) {
  return useQuery({
    queryKey: homeworkKeys.report(p),
    queryFn: () => homeworkApi.report(p),
    placeholderData: keepPreviousData,
  });
}

export function useHomeworkStudentReport(id: number | null) {
  return useQuery({
    queryKey: homeworkKeys.studentReport(id ?? 0),
    queryFn: () => homeworkApi.studentReport(id ?? 0),
    enabled: id !== null,
  });
}

/** Any staff mutation: refreshes every homework query afterwards. */
export function useHomeworkMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: homeworkKeys.all }),
  });
}

/* ------------------------------------ Portal hooks --------------------------------- */

export function usePortalHomework(studentId: number, p: PortalHomeworkListParams) {
  return useQuery({
    queryKey: homeworkKeys.portalList(studentId, p),
    queryFn: () => homeworkApi.portalList(studentId, p),
    placeholderData: keepPreviousData,
  });
}

export function usePortalHomeworkDetail(studentId: number, id: number | null) {
  return useQuery({
    queryKey: homeworkKeys.portalDetail(studentId, id ?? 0),
    queryFn: () => homeworkApi.portalGet(studentId, id ?? 0),
    enabled: id !== null,
  });
}

export function usePortalDaily(studentId: number, p: ListParams) {
  return useQuery({
    queryKey: homeworkKeys.portalDaily(studentId, p),
    queryFn: () => homeworkApi.portalDaily(studentId, p),
    placeholderData: keepPreviousData,
  });
}

export function usePortalHomeworkSubjects(studentId: number, enabled = true) {
  return useQuery({
    queryKey: homeworkKeys.portalSubjects(studentId),
    queryFn: () => homeworkApi.portalSubjects(studentId),
    enabled,
    staleTime: 60_000,
  });
}

export function usePortalHomeworkMutation<TVars, TResult = unknown>(
  studentId: number,
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: homeworkKeys.portal(studentId) }),
  });
}
