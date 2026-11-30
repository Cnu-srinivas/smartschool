import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  ActiveListParams,
  ClassFormValues,
  ClassSectionOption,
  ClassTeacher,
  ClassTeacherFormValues,
  ClassTeacherListParams,
  SchoolClass,
  Section,
  SectionFormValues,
  Subject,
  SubjectGroup,
  SubjectGroupFormValues,
  SubjectListParams,
  Timetable,
  TimetableEntryInput,
} from "./schemas";

export const academicsKeys = {
  all: ["academics"] as const,
  classes: (p?: ActiveListParams) => [...academicsKeys.all, "classes", p ?? {}] as const,
  sections: (p?: ActiveListParams) => [...academicsKeys.all, "sections", p ?? {}] as const,
  classSections: (p?: object) => [...academicsKeys.all, "class-sections", p ?? {}] as const,
  subjects: (p?: SubjectListParams) => [...academicsKeys.all, "subjects", p ?? {}] as const,
  groups: (p?: ListParams) => [...academicsKeys.all, "subject-groups", p ?? {}] as const,
  teachers: (p?: ClassTeacherListParams) =>
    [...academicsKeys.all, "class-teachers", p ?? {}] as const,
  classTimetable: (id: number) => [...academicsKeys.all, "timetable", "class", id] as const,
  timetableSubjects: (id: number) => [...academicsKeys.all, "timetable", "subjects", id] as const,
  teacherTimetable: (id: number | "me") =>
    [...academicsKeys.all, "timetable", "teacher", id] as const,
};

export const academicsApi = {
  classes: (p: ActiveListParams) => api.get<Page<SchoolClass>>("/classes", { query: { ...p } }),
  createClass: (b: ClassFormValues) => api.post<SchoolClass>("/classes", b),
  updateClass: (id: number, b: Partial<ClassFormValues>) =>
    api.patch<SchoolClass>(`/classes/${id}`, b),
  deleteClass: (id: number) => api.delete(`/classes/${id}`),

  sections: (p: ActiveListParams) => api.get<Page<Section>>("/sections", { query: { ...p } }),
  createSection: (b: SectionFormValues) => api.post<Section>("/sections", b),
  updateSection: (id: number, b: Partial<SectionFormValues>) =>
    api.patch<Section>(`/sections/${id}`, b),
  deleteSection: (id: number) => api.delete(`/sections/${id}`),

  classSections: (p: ActiveListParams & { class_id?: number }) =>
    api.get<Page<ClassSectionOption>>("/class-sections", { query: { ...p } }),

  subjects: (p: SubjectListParams) => api.get<Page<Subject>>("/subjects", { query: { ...p } }),
  createSubject: (b: object) => api.post<Subject>("/subjects", b),
  updateSubject: (id: number, b: object) => api.patch<Subject>(`/subjects/${id}`, b),
  deleteSubject: (id: number) => api.delete(`/subjects/${id}`),

  groups: (p: ListParams) => api.get<Page<SubjectGroup>>("/subject-groups", { query: { ...p } }),
  createGroup: (b: SubjectGroupFormValues) => api.post<SubjectGroup>("/subject-groups", b),
  updateGroup: (id: number, b: Partial<SubjectGroupFormValues>) =>
    api.patch<SubjectGroup>(`/subject-groups/${id}`, b),
  deleteGroup: (id: number) => api.delete(`/subject-groups/${id}`),

  teachers: (p: ClassTeacherListParams) =>
    api.get<Page<ClassTeacher>>("/class-teachers", { query: { ...p } }),
  createTeacher: (b: ClassTeacherFormValues) => api.post<ClassTeacher>("/class-teachers", b),
  deleteTeacher: (id: number) => api.delete(`/class-teachers/${id}`),

  classTimetable: (id: number) => api.get<Timetable>(`/timetables/class/${id}`),
  timetableSubjects: (id: number) => api.get<Subject[]>(`/timetables/class/${id}/subjects`),
  saveTimetable: (id: number, entries: TimetableEntryInput[]) =>
    api.put<Timetable>(`/timetables/class/${id}`, { entries }),
  teacherTimetable: (id: number | "me") => api.get<Timetable>(`/timetables/teacher/${id}`),
};

function useInvalidate() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: academicsKeys.all });
}

export const useClasses = (p: ActiveListParams) =>
  useQuery({
    queryKey: academicsKeys.classes(p),
    queryFn: () => academicsApi.classes(p),
    placeholderData: keepPreviousData,
  });
export const useSections = (p: ActiveListParams) =>
  useQuery({
    queryKey: academicsKeys.sections(p),
    queryFn: () => academicsApi.sections(p),
    placeholderData: keepPreviousData,
  });
export const useSubjects = (p: SubjectListParams) =>
  useQuery({
    queryKey: academicsKeys.subjects(p),
    queryFn: () => academicsApi.subjects(p),
    placeholderData: keepPreviousData,
  });
export const useSubjectGroups = (p: ListParams) =>
  useQuery({
    queryKey: academicsKeys.groups(p),
    queryFn: () => academicsApi.groups(p),
    placeholderData: keepPreviousData,
  });
export const useClassTeachers = (p: ClassTeacherListParams) =>
  useQuery({
    queryKey: academicsKeys.teachers(p),
    queryFn: () => academicsApi.teachers(p),
    placeholderData: keepPreviousData,
  });

/** Every class-section (for checkbox lists); max 200. */
export function useAllClassSections(enabled = true) {
  const params = { page: 1, size: 200 };
  return useQuery({
    queryKey: academicsKeys.classSections(params),
    queryFn: () => academicsApi.classSections(params),
    select: (page) => page.items,
    staleTime: 60_000,
    enabled,
  });
}

export function useAllSections(enabled = true) {
  const params = { page: 1, size: 200, sort: "name" };
  return useQuery({
    queryKey: academicsKeys.sections(params),
    queryFn: () => academicsApi.sections(params),
    select: (page) => page.items,
    enabled,
  });
}

export function useAllSubjects(enabled = true) {
  const params: SubjectListParams = { page: 1, size: 200, sort: "name" };
  return useQuery({
    queryKey: academicsKeys.subjects(params),
    queryFn: () => academicsApi.subjects(params),
    select: (page) => page.items,
    enabled,
  });
}

export function useClassTimetable(id: number | null) {
  return useQuery({
    queryKey: academicsKeys.classTimetable(id ?? 0),
    queryFn: () => academicsApi.classTimetable(id ?? 0),
    enabled: id !== null,
  });
}

export function useTimetableSubjects(id: number | null) {
  return useQuery({
    queryKey: academicsKeys.timetableSubjects(id ?? 0),
    queryFn: () => academicsApi.timetableSubjects(id ?? 0),
    enabled: id !== null,
  });
}

export function useTeacherTimetable(id: number | "me" | null) {
  return useQuery({
    queryKey: academicsKeys.teacherTimetable(id ?? 0),
    queryFn: () => academicsApi.teacherTimetable(id ?? "me"),
    enabled: id !== null,
    retry: false,
  });
}

/** Generic mutation that refreshes every academics query on success. */
export function useAcademicsMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: fn, onSuccess: () => invalidate() });
}
