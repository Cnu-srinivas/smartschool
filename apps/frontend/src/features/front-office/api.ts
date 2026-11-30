import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  Complaint,
  ComplaintListParams,
  DateRangeParams,
  Enquiry,
  EnquiryListParams,
  EnquiryStats,
  FollowUp,
  Lookup,
  LookupKind,
  PhoneCall,
  PhoneCallListParams,
  PostalKind,
  PostalRecord,
  Visitor,
  VisitorListParams,
} from "./schemas";

const BASE = "/front-office";
type Body = Record<string, unknown>;

/* ------------------------------------ Keys ------------------------------------ */

export const frontOfficeKeys = {
  all: ["front-office"] as const,
  lookups: (kind: LookupKind) => [...frontOfficeKeys.all, "lookups", kind] as const,
  lookupList: (kind: LookupKind, params: ListParams & { is_active?: boolean }) =>
    [...frontOfficeKeys.lookups(kind), params] as const,
  enquiries: () => [...frontOfficeKeys.all, "enquiries"] as const,
  enquiryList: (params: EnquiryListParams) =>
    [...frontOfficeKeys.enquiries(), "list", params] as const,
  enquiry: (id: number) => [...frontOfficeKeys.enquiries(), "detail", id] as const,
  enquiryStats: () => [...frontOfficeKeys.enquiries(), "stats"] as const,
  followUps: (id: number) => [...frontOfficeKeys.enquiries(), "follow-ups", id] as const,
  visitors: (params: VisitorListParams) => [...frontOfficeKeys.all, "visitors", params] as const,
  calls: (params: PhoneCallListParams) => [...frontOfficeKeys.all, "calls", params] as const,
  postal: (kind: PostalKind, params: DateRangeParams) =>
    [...frontOfficeKeys.all, "postal", kind, params] as const,
  complaints: (params: ComplaintListParams) =>
    [...frontOfficeKeys.all, "complaints", params] as const,
};

/* ---------------------------------- Fetchers ---------------------------------- */

export const frontOfficeApi = {
  lookups: (kind: LookupKind, params: ListParams & { is_active?: boolean }) =>
    api.get<Page<Lookup>>(`${BASE}/setup/${kind}`, { query: { ...params } }),
  createLookup: (kind: LookupKind, body: Body) => api.post<Lookup>(`${BASE}/setup/${kind}`, body),
  updateLookup: (kind: LookupKind, id: number, body: Body) =>
    api.patch<Lookup>(`${BASE}/setup/${kind}/${id}`, body),
  deleteLookup: (kind: LookupKind, id: number) => api.delete(`${BASE}/setup/${kind}/${id}`),

  enquiries: (params: EnquiryListParams) =>
    api.get<Page<Enquiry>>(`${BASE}/enquiries`, { query: { ...params } }),
  enquiry: (id: number) => api.get<Enquiry>(`${BASE}/enquiries/${id}`),
  enquiryStats: () => api.get<EnquiryStats>(`${BASE}/enquiries/stats`),
  createEnquiry: (body: Body) => api.post<Enquiry>(`${BASE}/enquiries`, body),
  updateEnquiry: (id: number, body: Body) => api.patch<Enquiry>(`${BASE}/enquiries/${id}`, body),
  deleteEnquiry: (id: number) => api.delete(`${BASE}/enquiries/${id}`),
  convertEnquiry: (id: number, body: Body) =>
    api.post<Enquiry>(`${BASE}/enquiries/${id}/convert`, body),
  followUps: (id: number) =>
    api.get<Page<FollowUp>>(`${BASE}/enquiries/${id}/follow-ups`, { query: { size: 200 } }),
  addFollowUp: (id: number, body: Body) =>
    api.post<Enquiry>(`${BASE}/enquiries/${id}/follow-ups`, body),
  deleteFollowUp: (id: number, followUpId: number) =>
    api.delete(`${BASE}/enquiries/${id}/follow-ups/${followUpId}`),

  visitors: (params: VisitorListParams) =>
    api.get<Page<Visitor>>(`${BASE}/visitors`, { query: { ...params } }),
  createVisitor: (body: Body) => api.post<Visitor>(`${BASE}/visitors`, body),
  updateVisitor: (id: number, body: Body) => api.patch<Visitor>(`${BASE}/visitors/${id}`, body),
  deleteVisitor: (id: number) => api.delete(`${BASE}/visitors/${id}`),
  checkOut: (id: number) => api.post<Visitor>(`${BASE}/visitors/${id}/check-out`, {}),
  uploadIdProof: (id: number, file: File) =>
    api.upload<Visitor>(`${BASE}/visitors/${id}/id-proof`, file),
  removeIdProof: (id: number) => api.delete<Visitor>(`${BASE}/visitors/${id}/id-proof`),
  downloadIdProof: (id: number, name: string) =>
    api.download(`${BASE}/visitors/${id}/id-proof`, name),

  calls: (params: PhoneCallListParams) =>
    api.get<Page<PhoneCall>>(`${BASE}/phone-calls`, { query: { ...params } }),
  createCall: (body: Body) => api.post<PhoneCall>(`${BASE}/phone-calls`, body),
  updateCall: (id: number, body: Body) => api.patch<PhoneCall>(`${BASE}/phone-calls/${id}`, body),
  deleteCall: (id: number) => api.delete(`${BASE}/phone-calls/${id}`),

  postal: (kind: PostalKind, params: DateRangeParams) =>
    api.get<Page<PostalRecord>>(`${BASE}/postal/${kind}`, { query: { ...params } }),
  createPostal: (kind: PostalKind, body: Body) =>
    api.post<PostalRecord>(`${BASE}/postal/${kind}`, body),
  updatePostal: (kind: PostalKind, id: number, body: Body) =>
    api.patch<PostalRecord>(`${BASE}/postal/${kind}/${id}`, body),
  deletePostal: (kind: PostalKind, id: number) => api.delete(`${BASE}/postal/${kind}/${id}`),
  uploadPostal: (kind: PostalKind, id: number, file: File) =>
    api.upload<PostalRecord>(`${BASE}/postal/${kind}/${id}/attachment`, file),
  removePostal: (kind: PostalKind, id: number) =>
    api.delete<PostalRecord>(`${BASE}/postal/${kind}/${id}/attachment`),
  downloadPostal: (kind: PostalKind, id: number, name: string) =>
    api.download(`${BASE}/postal/${kind}/${id}/attachment`, name),

  complaints: (params: ComplaintListParams) =>
    api.get<Page<Complaint>>(`${BASE}/complaints`, { query: { ...params } }),
  createComplaint: (body: Body) => api.post<Complaint>(`${BASE}/complaints`, body),
  updateComplaint: (id: number, body: Body) =>
    api.patch<Complaint>(`${BASE}/complaints/${id}`, body),
  deleteComplaint: (id: number) => api.delete(`${BASE}/complaints/${id}`),
  uploadComplaint: (id: number, file: File) =>
    api.upload<Complaint>(`${BASE}/complaints/${id}/attachment`, file),
  removeComplaint: (id: number) => api.delete<Complaint>(`${BASE}/complaints/${id}/attachment`),
  downloadComplaint: (id: number, name: string) =>
    api.download(`${BASE}/complaints/${id}/attachment`, name),
};

/* ------------------------------------ Hooks ------------------------------------ */

/** Mutation that refreshes every front office query on success. */
export function useFrontOfficeMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: frontOfficeKeys.all }),
  });
}

export function useLookups(
  kind: LookupKind,
  params: ListParams & { is_active?: boolean },
  enabled = true,
) {
  return useQuery({
    queryKey: frontOfficeKeys.lookupList(kind, params),
    queryFn: () => frontOfficeApi.lookups(kind, params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** Active lookup values as select options (max 200; enough for these short lists). */
export function useLookupOptions(kind: LookupKind) {
  const query = useLookups(kind, { page: 1, size: 200, is_active: true });
  return (query.data?.items ?? []).map((item) => ({ value: String(item.id), label: item.name }));
}

export function useEnquiries(params: EnquiryListParams) {
  return useQuery({
    queryKey: frontOfficeKeys.enquiryList(params),
    queryFn: () => frontOfficeApi.enquiries(params),
    placeholderData: keepPreviousData,
  });
}

export function useEnquiry(id: number | null) {
  return useQuery({
    queryKey: frontOfficeKeys.enquiry(id ?? 0),
    queryFn: () => frontOfficeApi.enquiry(id ?? 0),
    enabled: id !== null,
  });
}

export function useEnquiryStats() {
  return useQuery({
    queryKey: frontOfficeKeys.enquiryStats(),
    queryFn: frontOfficeApi.enquiryStats,
  });
}

export function useFollowUps(id: number | null, enabled = true) {
  return useQuery({
    queryKey: frontOfficeKeys.followUps(id ?? 0),
    queryFn: () => frontOfficeApi.followUps(id ?? 0),
    enabled: enabled && id !== null,
  });
}

export function useVisitors(params: VisitorListParams) {
  return useQuery({
    queryKey: frontOfficeKeys.visitors(params),
    queryFn: () => frontOfficeApi.visitors(params),
    placeholderData: keepPreviousData,
  });
}

export function usePhoneCalls(params: PhoneCallListParams) {
  return useQuery({
    queryKey: frontOfficeKeys.calls(params),
    queryFn: () => frontOfficeApi.calls(params),
    placeholderData: keepPreviousData,
  });
}

export function usePostal(kind: PostalKind, params: DateRangeParams) {
  return useQuery({
    queryKey: frontOfficeKeys.postal(kind, params),
    queryFn: () => frontOfficeApi.postal(kind, params),
    placeholderData: keepPreviousData,
  });
}

export function useComplaints(params: ComplaintListParams) {
  return useQuery({
    queryKey: frontOfficeKeys.complaints(params),
    queryFn: () => frontOfficeApi.complaints(params),
    placeholderData: keepPreviousData,
  });
}
