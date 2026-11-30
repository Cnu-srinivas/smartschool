import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  AlumniEvent,
  AlumniEventListParams,
  AlumniFilters,
  AlumniListParams,
  AlumniNotifyResult,
  Alumnus,
} from "./schemas";

export const alumniKeys = {
  all: ["alumni"] as const,
  list: (params: AlumniListParams) => [...alumniKeys.all, "list", params] as const,
  report: (params: AlumniListParams) => [...alumniKeys.all, "report", params] as const,
  filters: () => [...alumniKeys.all, "filters"] as const,
  events: () => [...alumniKeys.all, "events"] as const,
  eventList: (params: AlumniEventListParams) => [...alumniKeys.events(), "list", params] as const,
};

export const alumniApi = {
  list: (params: AlumniListParams) => api.get<Page<Alumnus>>("/alumni", { query: { ...params } }),
  report: (params: AlumniListParams) =>
    api.get<Page<Alumnus>>("/alumni/report", { query: { ...params } }),
  exportReport: (params: AlumniListParams) =>
    api.download("/alumni/report/export", "alumni-report.csv", { query: { ...params } }),
  filters: () => api.get<AlumniFilters>("/alumni/filters"),
  saveProfile: (studentId: number, body: Record<string, unknown>) =>
    api.put<Alumnus>(`/alumni/${studentId}/profile`, body),
  deleteProfile: (studentId: number) => api.delete(`/alumni/${studentId}/profile`),
  uploadPhoto: (studentId: number, file: File) =>
    api.upload<Alumnus>(`/alumni/${studentId}/photo`, file),
  removePhoto: (studentId: number) => api.delete<Alumnus>(`/alumni/${studentId}/photo`),

  events: (params: AlumniEventListParams) =>
    api.get<Page<AlumniEvent>>("/alumni/events", { query: { ...params } }),
  createEvent: (body: Record<string, unknown>) => api.post<AlumniEvent>("/alumni/events", body),
  updateEvent: (id: number, body: Record<string, unknown>) =>
    api.patch<AlumniEvent>(`/alumni/events/${id}`, body),
  deleteEvent: (id: number) => api.delete(`/alumni/events/${id}`),
  addPhoto: (id: number, file: File, caption: string) =>
    api.upload<AlumniEvent>(`/alumni/events/${id}/photos`, file, {
      fields: caption ? { caption } : undefined,
    }),
  removeEventPhoto: (id: number, photoId: number) =>
    api.delete<AlumniEvent>(`/alumni/events/${id}/photos/${photoId}`),
  notify: (id: number, body: { channels: ("email" | "sms")[]; resend: boolean }) =>
    api.post<AlumniNotifyResult>(`/alumni/events/${id}/notify`, body),
};

export function useAlumni(params: AlumniListParams) {
  return useQuery({
    queryKey: alumniKeys.list(params),
    queryFn: () => alumniApi.list(params),
    placeholderData: keepPreviousData,
  });
}

export function useAlumniReport(params: AlumniListParams) {
  return useQuery({
    queryKey: alumniKeys.report(params),
    queryFn: () => alumniApi.report(params),
    placeholderData: keepPreviousData,
  });
}

export function useAlumniFilters() {
  return useQuery({ queryKey: alumniKeys.filters(), queryFn: alumniApi.filters });
}

export function useAlumniEvents(params: AlumniEventListParams) {
  return useQuery({
    queryKey: alumniKeys.eventList(params),
    queryFn: () => alumniApi.events(params),
    placeholderData: keepPreviousData,
  });
}

export function useAlumniMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: alumniKeys.all }),
  });
}
