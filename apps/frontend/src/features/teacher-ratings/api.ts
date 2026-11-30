import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  TeacherRating,
  TeacherRatingListParams,
  TeacherRatingMine,
  TeacherRatingPortalList,
  TeacherRatingSummary,
} from "./schemas";

export const teacherRatingKeys = {
  all: ["teacher-ratings"] as const,
  list: (p: TeacherRatingListParams) => [...teacherRatingKeys.all, "list", p] as const,
  summary: (p: ListParams) => [...teacherRatingKeys.all, "summary", p] as const,
  portal: (studentId: number) => [...teacherRatingKeys.all, "portal", studentId] as const,
};

export const teacherRatingsApi = {
  list: (p: TeacherRatingListParams) =>
    api.get<Page<TeacherRating>>("/teacher-ratings", { query: { ...p } }),
  summary: (p: ListParams & { staff_id?: number }) =>
    api.get<Page<TeacherRatingSummary>>("/teacher-ratings/summary", { query: { ...p } }),
  approve: (id: number) => api.post<TeacherRating>(`/teacher-ratings/${id}/approve`),
  hide: (id: number) => api.post<TeacherRating>(`/teacher-ratings/${id}/hide`),
  remove: (id: number) => api.delete(`/teacher-ratings/${id}`),
  portalTeachers: (studentId: number) =>
    api.get<TeacherRatingPortalList>(`/portal/students/${studentId}/teachers`),
  rate: (studentId: number, body: { staff_id: number; rating: number; comment: string | null }) =>
    api.post<TeacherRatingMine>(`/portal/students/${studentId}/teacher-ratings`, body),
};

export function useTeacherRatings(p: TeacherRatingListParams) {
  return useQuery({
    queryKey: teacherRatingKeys.list(p),
    queryFn: () => teacherRatingsApi.list(p),
    placeholderData: keepPreviousData,
  });
}

export function useTeacherRatingSummary(p: ListParams & { staff_id?: number }) {
  return useQuery({
    queryKey: teacherRatingKeys.summary(p),
    queryFn: () => teacherRatingsApi.summary(p),
    placeholderData: keepPreviousData,
  });
}

export function usePortalTeachers(studentId: number) {
  return useQuery({
    queryKey: teacherRatingKeys.portal(studentId),
    queryFn: () => teacherRatingsApi.portalTeachers(studentId),
  });
}

export function useTeacherRatingMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  options: { silentError?: boolean } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    meta: options.silentError ? { silentError: true } : undefined,
    onSuccess: () => qc.invalidateQueries({ queryKey: teacherRatingKeys.all }),
  });
}
