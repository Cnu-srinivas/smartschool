import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  Admission,
  AdmissionListItem,
  AdmissionListParams,
  AdmissionSettings,
  ApproveResult,
  PublicForm,
  PublicStatus,
  SubmitResult,
} from "./schemas";

export const admissionKeys = {
  all: ["admissions"] as const,
  list: (p: AdmissionListParams) => [...admissionKeys.all, "list", p] as const,
  detail: (id: number) => [...admissionKeys.all, "detail", id] as const,
  settings: () => [...admissionKeys.all, "settings"] as const,
  publicForm: () => ["public-admission-form"] as const,
};

const PUBLIC = { anonymous: true, skipAuthRefresh: true } as const;

export const admissionsApi = {
  publicForm: () => api.get<PublicForm>("/public/admissions/form", PUBLIC),
  submit: (data: Record<string, unknown>, photo: File | null, documents: File[]) => {
    const form = new FormData();
    form.append("data", JSON.stringify(data));
    if (photo) form.append("photo", photo);
    for (const doc of documents) form.append("documents", doc);
    return api.post<SubmitResult>("/public/admissions", form, PUBLIC);
  },
  status: (body: { reference_no: string; date_of_birth: string }) =>
    api.post<PublicStatus>("/public/admissions/status", body, PUBLIC),

  list: (p: AdmissionListParams) =>
    api.get<Page<AdmissionListItem>>("/admissions", { query: { ...p } }),
  get: (id: number) => api.get<Admission>(`/admissions/${id}`),
  update: (id: number, body: Record<string, unknown>) =>
    api.patch<Admission>(`/admissions/${id}`, body),
  approve: (id: number, body: Record<string, unknown>) =>
    api.post<ApproveResult>(`/admissions/${id}/approve`, body),
  reject: (id: number, reason: string) =>
    api.post<Admission>(`/admissions/${id}/reject`, { reason }),
  remove: (id: number) => api.delete(`/admissions/${id}`),
  settings: () => api.get<AdmissionSettings>("/admissions/settings"),
  updateSettings: (body: Partial<AdmissionSettings>) =>
    api.put<AdmissionSettings>("/admissions/settings", body),
};

export function usePublicAdmissionForm() {
  return useQuery({
    queryKey: admissionKeys.publicForm(),
    queryFn: admissionsApi.publicForm,
    retry: false,
  });
}

export function useAdmissions(p: AdmissionListParams) {
  return useQuery({
    queryKey: admissionKeys.list(p),
    queryFn: () => admissionsApi.list(p),
    placeholderData: keepPreviousData,
  });
}

export function useAdmission(id: number) {
  return useQuery({ queryKey: admissionKeys.detail(id), queryFn: () => admissionsApi.get(id) });
}

export function useAdmissionSettings() {
  return useQuery({ queryKey: admissionKeys.settings(), queryFn: admissionsApi.settings });
}

export function useAdmissionMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: admissionKeys.all });
      void qc.invalidateQueries({ queryKey: ["students"] });
    },
  });
}
