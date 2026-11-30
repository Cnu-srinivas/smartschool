import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  MultiClassEnrollment,
  MultiClassListParams,
  MultiClassSetResult,
  MultiClassStudent,
} from "./schemas";

export const multiClassKeys = {
  all: ["multi-class"] as const,
  lists: () => [...multiClassKeys.all, "list"] as const,
  list: (p: MultiClassListParams) => [...multiClassKeys.lists(), p] as const,
};

export const multiClassApi = {
  list: (p: MultiClassListParams) =>
    api.get<Page<MultiClassStudent>>("/multi-class-students", { query: { ...p } }),
  get: (studentId: number) => api.get<MultiClassStudent>(`/multi-class-students/${studentId}`),
  setSections: (studentId: number, classSectionIds: number[]) =>
    api.put<MultiClassSetResult>(`/multi-class-students/${studentId}`, {
      class_section_ids: classSectionIds,
    }),
  add: (body: { student_id: number; class_section_id: number; note?: string | null }) =>
    api.post<MultiClassEnrollment>("/multi-class-enrollments", body),
  remove: (id: number) => api.delete(`/multi-class-enrollments/${id}`),
};

export function useMultiClassStudents(p: MultiClassListParams) {
  return useQuery({
    queryKey: multiClassKeys.list(p),
    queryFn: () => multiClassApi.list(p),
    placeholderData: keepPreviousData,
  });
}

export function useMultiClassMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: multiClassKeys.all }),
  });
}
