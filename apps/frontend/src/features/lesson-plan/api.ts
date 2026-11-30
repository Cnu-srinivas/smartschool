import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  EntryListParams,
  Lesson,
  LessonCopyRequest,
  LessonCopyResult,
  LessonCopyYear,
  LessonListParams,
  LessonPlanComment,
  LessonPlanEntry,
  LessonPlanFile,
  LessonPlanPeriod,
  LessonPlanSubjectOption,
  PortalLessonPlanDetail,
  PortalLessonPlanEntry,
  SyllabusReport,
  SyllabusStatus,
  TeacherReportParams,
  TeacherSyllabusReport,
  Topic,
  TopicListParams,
} from "./schemas";

const BASE = "/lesson-plan";
const portalBase = (studentId: number) => `/portal/students/${studentId}`;

export const lessonPlanKeys = {
  all: ["lesson-plan"] as const,
  lessons: (p: LessonListParams) => [...lessonPlanKeys.all, "lessons", p] as const,
  topics: (p: TopicListParams) => [...lessonPlanKeys.all, "topics", p] as const,
  subjects: (csId: number) => [...lessonPlanKeys.all, "subjects", csId] as const,
  periods: (p: object) => [...lessonPlanKeys.all, "periods", p] as const,
  syllabus: (csId: number, subjectId?: number) =>
    [...lessonPlanKeys.all, "syllabus", csId, subjectId ?? 0] as const,
  entries: (p: EntryListParams) => [...lessonPlanKeys.all, "entries", p] as const,
  entry: (id: number) => [...lessonPlanKeys.all, "entry", id] as const,
  comments: (id: number) => [...lessonPlanKeys.all, "comments", id] as const,
  syllabusReport: (csId: number, subjectId?: number) =>
    [...lessonPlanKeys.all, "report", "syllabus", csId, subjectId ?? 0] as const,
  teacherReport: (p: TeacherReportParams) =>
    [...lessonPlanKeys.all, "report", "teacher", p] as const,
  portal: (studentId: number) => [...lessonPlanKeys.all, "portal", studentId] as const,
  portalPlans: (studentId: number, p: object) =>
    [...lessonPlanKeys.portal(studentId), "plans", p] as const,
  portalPlan: (studentId: number, id: number) =>
    [...lessonPlanKeys.portal(studentId), "plan", id] as const,
  portalSyllabus: (studentId: number) => [...lessonPlanKeys.portal(studentId), "syllabus"] as const,
};

export interface EntryBody {
  topic_id: number;
  plan_date: string;
  timetable_entry_id: number | null;
  time_from: string | null;
  time_to: string | null;
  staff_id: number | null;
  sub_topic: string | null;
  teaching_method: string | null;
  general_objectives: string | null;
  previous_knowledge: string | null;
  comprehensive_questions: string | null;
  presentation: string | null;
  lecture_video_url: string | null;
  attachment_file_ids: number[];
}

export const lessonPlanApi = {
  /** `academicYearId` overrides the selected year (copying from an old year). */
  subjectOptions: (classSectionId: number, academicYearId?: number) =>
    api.get<LessonPlanSubjectOption[]>(`${BASE}/subject-options`, {
      query: { class_section_id: classSectionId, academic_year_id: academicYearId },
    }),
  periods: (p: { class_section_id?: number; staff_id?: number; date?: string }) =>
    api.get<LessonPlanPeriod[]>(`${BASE}/periods`, { query: { ...p } }),

  lessons: (p: LessonListParams) => api.get<Page<Lesson>>(`${BASE}/lessons`, { query: { ...p } }),
  createLessons: (body: { class_section_id: number; subject_id: number; names: string[] }) =>
    api.post<Lesson[]>(`${BASE}/lessons`, body),
  updateLesson: (id: number, body: { name?: string; sort_order?: number | null }) =>
    api.patch<Lesson>(`${BASE}/lessons/${id}`, body),
  deleteLesson: (id: number) => api.delete(`${BASE}/lessons/${id}`),

  topics: (p: TopicListParams) => api.get<Page<Topic>>(`${BASE}/topics`, { query: { ...p } }),
  createTopics: (body: { lesson_id: number; names: string[] }) =>
    api.post<Topic[]>(`${BASE}/topics`, body),
  updateTopic: (id: number, body: { name?: string; sort_order?: number | null }) =>
    api.patch<Topic>(`${BASE}/topics/${id}`, body),
  deleteTopic: (id: number) => api.delete(`${BASE}/topics/${id}`),
  setTopicStatus: (id: number, completedOn: string | null) =>
    api.put<Topic>(`${BASE}/topics/${id}/status`, { completed_on: completedOn }),
  syllabus: (classSectionId: number, subjectId?: number) =>
    api.get<SyllabusStatus>(`${BASE}/syllabus-status`, {
      query: { class_section_id: classSectionId, subject_id: subjectId },
    }),

  entries: (p: EntryListParams) =>
    api.get<Page<LessonPlanEntry>>(`${BASE}/entries`, { query: { ...p } }),
  entry: (id: number) => api.get<LessonPlanEntry>(`${BASE}/entries/${id}`),
  createEntry: (body: EntryBody) => api.post<LessonPlanEntry>(`${BASE}/entries`, body),
  updateEntry: (id: number, body: Partial<EntryBody>) =>
    api.patch<LessonPlanEntry>(`${BASE}/entries/${id}`, body),
  deleteEntry: (id: number) => api.delete(`${BASE}/entries/${id}`),
  upload: (file: File) => api.upload<LessonPlanFile>(`${BASE}/entries/attachments`, file),
  downloadAttachment: (entryId: number, file: LessonPlanFile) =>
    api.download(`${BASE}/entries/${entryId}/attachments/${file.file_id}`, file.original_name),
  comments: (entryId: number) =>
    api.get<Page<LessonPlanComment>>(`${BASE}/entries/${entryId}/comments`, {
      query: { size: 200 },
    }),
  addComment: (entryId: number, message: string) =>
    api.post<LessonPlanComment>(`${BASE}/entries/${entryId}/comments`, { message }),
  deleteComment: (id: number) => api.delete(`${BASE}/comments/${id}`),

  copyYears: () => api.get<LessonCopyYear[]>(`${BASE}/copy/years`),
  copyPreview: (body: LessonCopyRequest) =>
    api.post<LessonCopyResult>(`${BASE}/copy/preview`, body),
  copyApply: (body: LessonCopyRequest) => api.post<LessonCopyResult>(`${BASE}/copy`, body),

  syllabusReport: (classSectionId: number, subjectId?: number) =>
    api.get<SyllabusReport>(`${BASE}/reports/syllabus-status`, {
      query: { class_section_id: classSectionId, subject_id: subjectId },
    }),
  syllabusReportCsv: (classSectionId: number, detail: "subjects" | "topics") =>
    api.download(`${BASE}/reports/syllabus-status`, `syllabus-status-${detail}.csv`, {
      query: { class_section_id: classSectionId, detail, format: "csv" },
    }),
  teacherReport: (p: TeacherReportParams) =>
    api.get<TeacherSyllabusReport>(`${BASE}/reports/teacher-syllabus-status`, {
      query: { ...p },
    }),
  teacherReportCsv: (p: TeacherReportParams) =>
    api.download(`${BASE}/reports/teacher-syllabus-status`, "teacher-syllabus-status.csv", {
      query: { ...p, format: "csv" },
    }),

  portalPlans: (studentId: number, p: ListParams & { date_from?: string; date_to?: string }) =>
    api.get<Page<PortalLessonPlanEntry>>(`${portalBase(studentId)}/lesson-plan`, {
      query: { ...p },
    }),
  portalPlan: (studentId: number, id: number) =>
    api.get<PortalLessonPlanDetail>(`${portalBase(studentId)}/lesson-plan/${id}`),
  portalDownload: (studentId: number, entryId: number, file: LessonPlanFile) =>
    api.download(
      `${portalBase(studentId)}/lesson-plan/${entryId}/attachments/${file.file_id}`,
      file.original_name,
    ),
  portalComment: (studentId: number, entryId: number, message: string) =>
    api.post<LessonPlanComment>(`${portalBase(studentId)}/lesson-plan/${entryId}/comments`, {
      message,
    }),
  portalDeleteComment: (studentId: number, entryId: number, commentId: number) =>
    api.delete(`${portalBase(studentId)}/lesson-plan/${entryId}/comments/${commentId}`),
  portalSyllabus: (studentId: number) =>
    api.get<SyllabusStatus | null>(`${portalBase(studentId)}/syllabus-status`),
};

/* ------------------------------------ Hooks ------------------------------------ */

export function useLessonPlanSubjects(
  classSectionId: number | null | undefined,
  academicYearId?: number,
) {
  return useQuery({
    queryKey: [...lessonPlanKeys.subjects(classSectionId ?? 0), academicYearId ?? 0],
    queryFn: () => lessonPlanApi.subjectOptions(classSectionId ?? 0, academicYearId),
    enabled: Boolean(classSectionId),
    staleTime: 60_000,
  });
}

export function useCopyYears() {
  return useQuery({
    queryKey: [...lessonPlanKeys.all, "copy-years"],
    queryFn: lessonPlanApi.copyYears,
    staleTime: 5 * 60_000,
  });
}

export function useLessons(p: LessonListParams, enabled = true) {
  return useQuery({
    queryKey: lessonPlanKeys.lessons(p),
    queryFn: () => lessonPlanApi.lessons(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useTopics(p: TopicListParams, enabled = true) {
  return useQuery({
    queryKey: lessonPlanKeys.topics(p),
    queryFn: () => lessonPlanApi.topics(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function usePeriods(p: { class_section_id?: number; staff_id?: number; date?: string }) {
  return useQuery({
    queryKey: lessonPlanKeys.periods(p),
    queryFn: () => lessonPlanApi.periods(p),
    enabled: Boolean(p.class_section_id || p.staff_id),
  });
}

export function useSyllabus(classSectionId: number | null, subjectId?: number) {
  return useQuery({
    queryKey: lessonPlanKeys.syllabus(classSectionId ?? 0, subjectId),
    queryFn: () => lessonPlanApi.syllabus(classSectionId ?? 0, subjectId),
    enabled: classSectionId !== null,
  });
}

export function useEntries(p: EntryListParams) {
  return useQuery({
    queryKey: lessonPlanKeys.entries(p),
    queryFn: () => lessonPlanApi.entries(p),
    placeholderData: keepPreviousData,
  });
}

export function useEntry(id: number | null) {
  return useQuery({
    queryKey: lessonPlanKeys.entry(id ?? 0),
    queryFn: () => lessonPlanApi.entry(id ?? 0),
    enabled: id !== null,
  });
}

export function useComments(entryId: number | null, enabled = true) {
  return useQuery({
    queryKey: lessonPlanKeys.comments(entryId ?? 0),
    queryFn: () => lessonPlanApi.comments(entryId ?? 0),
    enabled: entryId !== null && enabled,
  });
}

export function useSyllabusReport(classSectionId: number | null) {
  return useQuery({
    queryKey: lessonPlanKeys.syllabusReport(classSectionId ?? 0),
    queryFn: () => lessonPlanApi.syllabusReport(classSectionId ?? 0),
    enabled: classSectionId !== null,
  });
}

export function useTeacherReport(p: TeacherReportParams) {
  return useQuery({
    queryKey: lessonPlanKeys.teacherReport(p),
    queryFn: () => lessonPlanApi.teacherReport(p),
    placeholderData: keepPreviousData,
  });
}

export function useLessonPlanMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: lessonPlanKeys.all }),
  });
}

export function usePortalPlans(studentId: number, p: { date_from: string; date_to: string }) {
  const params = { ...p, size: 100 };
  return useQuery({
    queryKey: lessonPlanKeys.portalPlans(studentId, params),
    queryFn: () => lessonPlanApi.portalPlans(studentId, params),
    placeholderData: keepPreviousData,
  });
}

export function usePortalPlan(studentId: number, id: number | null) {
  return useQuery({
    queryKey: lessonPlanKeys.portalPlan(studentId, id ?? 0),
    queryFn: () => lessonPlanApi.portalPlan(studentId, id ?? 0),
    enabled: id !== null,
  });
}

export function usePortalSyllabus(studentId: number, enabled: boolean) {
  return useQuery({
    queryKey: lessonPlanKeys.portalSyllabus(studentId),
    queryFn: () => lessonPlanApi.portalSyllabus(studentId),
    enabled,
  });
}

export function usePortalLessonPlanMutation<TVars, TResult = unknown>(
  studentId: number,
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: lessonPlanKeys.portal(studentId) }),
  });
}
