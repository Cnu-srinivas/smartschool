import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, downloadFile } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  Cv,
  CvData,
  CvSettings,
  CvStudentListItem,
  CvStudentListParams,
  PortalCv,
} from "./schemas";

export const cvKeys = {
  all: ["student-cv"] as const,
  settings: () => [...cvKeys.all, "settings"] as const,
  students: (params: CvStudentListParams) => [...cvKeys.all, "students", params] as const,
  cv: (studentId: number) => [...cvKeys.all, "cv", studentId] as const,
  portal: (studentId: number) => [...cvKeys.all, "portal", studentId] as const,
};

export const cvApi = {
  settings: () => api.get<CvSettings>("/student-cv/settings"),
  updateSettings: (body: Partial<CvSettings>) => api.put<CvSettings>("/student-cv/settings", body),
  students: (params: CvStudentListParams) =>
    api.get<Page<CvStudentListItem>>("/student-cv/students", { query: { ...params } }),
  cv: (studentId: number) => api.get<Cv>(`/student-cv/students/${studentId}`),
  save: (studentId: number, body: CvData) => api.put<Cv>(`/student-cv/students/${studentId}`, body),
  remove: (studentId: number) => api.delete(`/student-cv/students/${studentId}`),
  download: (studentId: number) =>
    api.download(`/student-cv/students/${studentId}/pdf`, `cv-${studentId}.pdf`),
  bulkDownload: (studentIds: number[]) =>
    downloadFile("/student-cv/download", "student-cvs.pdf", {
      method: "POST",
      body: { student_ids: studentIds },
    }),
  portal: (studentId: number) => api.get<PortalCv>(`/portal/students/${studentId}/cv`),
  portalSave: (studentId: number, body: CvData) =>
    api.put<PortalCv>(`/portal/students/${studentId}/cv`, body),
  portalDownload: (studentId: number) =>
    api.download(`/portal/students/${studentId}/cv/pdf`, `cv-${studentId}.pdf`),
};

export function useCvSettings() {
  return useQuery({ queryKey: cvKeys.settings(), queryFn: cvApi.settings });
}

export function useCvStudents(params: CvStudentListParams) {
  return useQuery({
    queryKey: cvKeys.students(params),
    queryFn: () => cvApi.students(params),
    placeholderData: keepPreviousData,
  });
}

export function useStudentCv(studentId: number) {
  return useQuery({ queryKey: cvKeys.cv(studentId), queryFn: () => cvApi.cv(studentId) });
}

export function usePortalCv(studentId: number | null) {
  return useQuery({
    queryKey: cvKeys.portal(studentId ?? 0),
    queryFn: () => cvApi.portal(studentId ?? 0),
    enabled: studentId !== null,
  });
}

export function useCvMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: cvKeys.all }),
  });
}
