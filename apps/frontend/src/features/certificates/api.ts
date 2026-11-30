import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, downloadFile, openFile } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  CertificateGenerateInput,
  CertificateIssue,
  CertificateIssueListParams,
  CertificatePlaceholder,
  CertificatePreview,
  CertificatePreviewInput,
  CertificateTemplate,
  CertificateTemplateListParams,
  IdCardFields,
  IdCardKind,
  IdCardTemplate,
  IdCardTemplateListParams,
  StaffCardOption,
  StudentOption,
  StudentOptionParams,
} from "./schemas";

/* ------------------------------------ Keys ------------------------------------ */

export const certificateKeys = {
  all: ["certificates"] as const,
  templates: () => [...certificateKeys.all, "templates"] as const,
  templateList: (params: CertificateTemplateListParams) =>
    [...certificateKeys.templates(), "list", params] as const,
  template: (id: number) => [...certificateKeys.templates(), "detail", id] as const,
  placeholders: () => [...certificateKeys.all, "placeholders"] as const,
  issues: () => [...certificateKeys.all, "issues"] as const,
  issueList: (params: CertificateIssueListParams) =>
    [...certificateKeys.issues(), "list", params] as const,
  studentOptions: (params: StudentOptionParams) =>
    [...certificateKeys.all, "student-options", params] as const,
};

export const idCardKeys = {
  all: ["id-cards"] as const,
  fields: () => [...idCardKeys.all, "fields"] as const,
  templates: (kind: IdCardKind) => [...idCardKeys.all, kind, "templates"] as const,
  templateList: (kind: IdCardKind, params: IdCardTemplateListParams) =>
    [...idCardKeys.templates(kind), params] as const,
  staffOptions: (params: object) => [...idCardKeys.all, "staff-options", params] as const,
};

export type ImageSlot = "background" | "signature" | "logo";

/* ---------------------------------- Fetchers ---------------------------------- */

const cardBase = (kind: IdCardKind) => `/id-cards/${kind}-templates`;

export const certificatesApi = {
  templates: (params: CertificateTemplateListParams) =>
    api.get<Page<CertificateTemplate>>("/certificate-templates", { query: { ...params } }),
  template: (id: number) => api.get<CertificateTemplate>(`/certificate-templates/${id}`),
  createTemplate: (body: Record<string, unknown>) =>
    api.post<CertificateTemplate>("/certificate-templates", body),
  updateTemplate: (id: number, body: Record<string, unknown>) =>
    api.patch<CertificateTemplate>(`/certificate-templates/${id}`, body),
  deleteTemplate: (id: number) => api.delete(`/certificate-templates/${id}`),
  uploadImage: (id: number, slot: "background" | "signature", file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.put<CertificateTemplate>(`/certificate-templates/${id}/images/${slot}`, form);
  },
  removeImage: (id: number, slot: "background" | "signature") =>
    api.delete<CertificateTemplate>(`/certificate-templates/${id}/images/${slot}`),
  preview: (body: CertificatePreviewInput) =>
    api.post<CertificatePreview>("/certificate-templates/preview", body),
  previewPdf: (id: number) => openFile(`/certificate-templates/${id}/preview.pdf`),
  placeholders: () => api.get<CertificatePlaceholder[]>("/certificates/placeholders"),
  studentOptions: (params: StudentOptionParams) =>
    api.get<Page<StudentOption>>("/certificates/student-options", { query: { ...params } }),
  generate: (body: CertificateGenerateInput) =>
    downloadFile("/certificates/generate", "certificates.pdf", { method: "POST", body }),
  issues: (params: CertificateIssueListParams) =>
    api.get<Page<CertificateIssue>>("/certificates/issued", { query: { ...params } }),
  verify: (serialNo: string) =>
    api.get<CertificateIssue>("/certificates/verify", { query: { serial_no: serialNo } }),
  revoke: (id: number, reason: string) =>
    api.post<CertificateIssue>(`/certificates/issued/${id}/revoke`, { reason }),
  reprint: (id: number) => openFile(`/certificates/issued/${id}/pdf`),
};

export const idCardsApi = {
  fields: () => api.get<IdCardFields>("/id-cards/fields"),
  templates: (kind: IdCardKind, params: IdCardTemplateListParams) =>
    api.get<Page<IdCardTemplate>>(cardBase(kind), { query: { ...params } }),
  createTemplate: (kind: IdCardKind, body: Record<string, unknown>) =>
    api.post<IdCardTemplate>(cardBase(kind), body),
  updateTemplate: (kind: IdCardKind, id: number, body: Record<string, unknown>) =>
    api.patch<IdCardTemplate>(`${cardBase(kind)}/${id}`, body),
  deleteTemplate: (kind: IdCardKind, id: number) => api.delete(`${cardBase(kind)}/${id}`),
  uploadImage: (kind: IdCardKind, id: number, slot: ImageSlot, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.put<IdCardTemplate>(`${cardBase(kind)}/${id}/images/${slot}`, form);
  },
  removeImage: (kind: IdCardKind, id: number, slot: ImageSlot) =>
    api.delete<IdCardTemplate>(`${cardBase(kind)}/${id}/images/${slot}`),
  previewPdf: (kind: IdCardKind, id: number) => openFile(`${cardBase(kind)}/${id}/preview.pdf`),
  staffOptions: (params: { q?: string; page?: number; size?: number }) =>
    api.get<Page<StaffCardOption>>("/id-cards/staff-options", { query: { ...params } }),
  generateStudents: (templateId: number, studentIds: number[]) =>
    downloadFile("/id-cards/students/generate", "student-id-cards.pdf", {
      method: "POST",
      body: { template_id: templateId, student_ids: studentIds },
    }),
  generateStaff: (templateId: number, staffIds: number[]) =>
    downloadFile("/id-cards/staff/generate", "staff-id-cards.pdf", {
      method: "POST",
      body: { template_id: templateId, staff_ids: staffIds },
    }),
};

/* ----------------------------------- Hooks ------------------------------------ */

export function useCertificateTemplates(params: CertificateTemplateListParams) {
  return useQuery({
    queryKey: certificateKeys.templateList(params),
    queryFn: () => certificatesApi.templates(params),
    placeholderData: keepPreviousData,
  });
}

export function usePlaceholders(enabled = true) {
  return useQuery({
    queryKey: certificateKeys.placeholders(),
    queryFn: certificatesApi.placeholders,
    staleTime: 10 * 60_000,
    enabled,
  });
}

export function useCertificateIssues(params: CertificateIssueListParams) {
  return useQuery({
    queryKey: certificateKeys.issueList(params),
    queryFn: () => certificatesApi.issues(params),
    placeholderData: keepPreviousData,
  });
}

export function useStudentOptions(params: StudentOptionParams, enabled = true) {
  return useQuery({
    queryKey: certificateKeys.studentOptions(params),
    queryFn: () => certificatesApi.studentOptions(params),
    enabled,
  });
}

/** Any certificate mutation refreshes templates and the register. */
export function useCertificateMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: certificateKeys.all }),
  });
}

export function useIdCardFields() {
  return useQuery({
    queryKey: idCardKeys.fields(),
    queryFn: idCardsApi.fields,
    staleTime: 10 * 60_000,
  });
}

export function useIdCardTemplates(kind: IdCardKind, params: IdCardTemplateListParams) {
  return useQuery({
    queryKey: idCardKeys.templateList(kind, params),
    queryFn: () => idCardsApi.templates(kind, params),
    placeholderData: keepPreviousData,
  });
}

export function useStaffCardOptions(params: { q?: string; page?: number; size?: number }) {
  return useQuery({
    queryKey: idCardKeys.staffOptions(params),
    queryFn: () => idCardsApi.staffOptions(params),
    placeholderData: keepPreviousData,
  });
}

export function useIdCardMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: idCardKeys.all }),
  });
}
