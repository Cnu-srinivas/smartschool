import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import type { AcademicYear, AcademicYearInput, AcademicYearListParams } from "./schemas";

export const academicYearKeys = {
  all: ["academic-years"] as const,
  lists: () => [...academicYearKeys.all, "list"] as const,
  list: (params: AcademicYearListParams) => [...academicYearKeys.lists(), params] as const,
  options: () => [...academicYearKeys.all, "options"] as const,
  detail: (id: number) => [...academicYearKeys.all, "detail", id] as const,
};

export const academicYearsApi = {
  list: (params: AcademicYearListParams) =>
    api.get<Page<AcademicYear>>("/academic-years", { query: { ...params } }),
  get: (id: number) => api.get<AcademicYear>(`/academic-years/${id}`),
  create: (body: AcademicYearInput) => api.post<AcademicYear>("/academic-years", body),
  update: (id: number, body: Partial<AcademicYearInput>) =>
    api.patch<AcademicYear>(`/academic-years/${id}`, body),
  remove: (id: number) => api.delete(`/academic-years/${id}`),
  setCurrent: (id: number) => api.post<AcademicYear>(`/academic-years/${id}/set-current`),
};

export function useAcademicYears(params: AcademicYearListParams) {
  return useQuery({
    queryKey: academicYearKeys.list(params),
    queryFn: () => academicYearsApi.list(params),
    placeholderData: keepPreviousData,
  });
}

/** All years (newest first) for pickers such as the top-bar switcher. */
export function useAcademicYearOptions(enabled = true) {
  return useQuery({
    queryKey: academicYearKeys.options(),
    queryFn: () => academicYearsApi.list({ page: 1, size: 100, sort: "-start_date" }),
    select: (page) => page.items,
    staleTime: 5 * 60_000,
    enabled,
  });
}

function useInvalidateYears() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: academicYearKeys.all });
}

export function useCreateAcademicYear() {
  const invalidate = useInvalidateYears();
  return useMutation({ mutationFn: academicYearsApi.create, onSuccess: invalidate });
}

export function useUpdateAcademicYear() {
  const invalidate = useInvalidateYears();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<AcademicYearInput> }) =>
      academicYearsApi.update(id, body),
    onSuccess: invalidate,
  });
}

export function useDeleteAcademicYear() {
  const invalidate = useInvalidateYears();
  return useMutation({ mutationFn: academicYearsApi.remove, onSuccess: invalidate });
}

export function useSetCurrentAcademicYear() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: academicYearsApi.setCurrent,
    onSuccess: () => {
      // The current year feeds /auth/me, settings and every year-scoped list.
      void queryClient.invalidateQueries();
    },
  });
}
