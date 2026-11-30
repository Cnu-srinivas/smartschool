import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  CustomFieldDefinition,
  CustomFieldEntity,
  CustomFieldListParams,
  PortalProfileUpdateInfo,
  PortalProfileUpdateResult,
  ProfileRequest,
  ProfileRequestListParams,
  ProfileUpdateSettings,
  ProfileUpdateSettingsBody,
  SystemFields,
} from "./schemas";

export const customFieldKeys = {
  all: ["custom-fields"] as const,
  lists: () => [...customFieldKeys.all, "list"] as const,
  list: (p: CustomFieldListParams) => [...customFieldKeys.lists(), p] as const,
  active: (entity: CustomFieldEntity) => [...customFieldKeys.all, "active", entity] as const,
  system: (entity: CustomFieldEntity) => [...customFieldKeys.all, "system", entity] as const,
  profileSettings: () => [...customFieldKeys.all, "profile-settings"] as const,
  requests: () => [...customFieldKeys.all, "profile-requests"] as const,
  requestList: (p: ProfileRequestListParams) => [...customFieldKeys.requests(), p] as const,
  portal: (studentId: number) => [...customFieldKeys.all, "portal", studentId] as const,
};

export const customFieldsApi = {
  list: (p: CustomFieldListParams) =>
    api.get<Page<CustomFieldDefinition>>("/custom-fields", { query: { ...p } }),
  active: (entity: CustomFieldEntity) =>
    api.get<CustomFieldDefinition[]>("/custom-fields/active", { query: { entity } }),
  create: (body: Record<string, unknown>) =>
    api.post<CustomFieldDefinition>("/custom-fields", body),
  update: (id: number, body: Record<string, unknown>) =>
    api.patch<CustomFieldDefinition>(`/custom-fields/${id}`, body),
  remove: (id: number) => api.delete(`/custom-fields/${id}`),
  systemFields: (entity: CustomFieldEntity) => api.get<SystemFields>(`/system-fields/${entity}`),
  updateSystemFields: (
    entity: CustomFieldEntity,
    fields: { key: string; is_enabled: boolean; is_required: boolean }[],
  ) => api.put<SystemFields>(`/system-fields/${entity}`, { fields }),
  profileSettings: () => api.get<ProfileUpdateSettings>("/student-profile-update/settings"),
  updateProfileSettings: (body: ProfileUpdateSettingsBody) =>
    api.put<ProfileUpdateSettings>("/student-profile-update/settings", body),
  requests: (p: ProfileRequestListParams) =>
    api.get<Page<ProfileRequest>>("/student-profile-update/requests", { query: { ...p } }),
  review: (id: number, action: "approve" | "reject", note: string | null) =>
    api.post<ProfileRequest>(`/student-profile-update/requests/${id}/${action}`, { note }),
  portalInfo: (studentId: number) =>
    api.get<PortalProfileUpdateInfo>(`/portal/students/${studentId}/profile-update`),
  portalSubmit: (studentId: number, fields: Record<string, unknown>) =>
    api.patch<PortalProfileUpdateResult>(`/portal/students/${studentId}/profile`, { fields }),
  portalCancel: (studentId: number, requestId: number) =>
    api.post<ProfileRequest>(
      `/portal/students/${studentId}/profile-update/requests/${requestId}/cancel`,
    ),
};

export function useCustomFields(p: CustomFieldListParams) {
  return useQuery({
    queryKey: customFieldKeys.list(p),
    queryFn: () => customFieldsApi.list(p),
    placeholderData: keepPreviousData,
  });
}

/** Active definitions of an entity in display order (profile forms and detail pages). */
export function useActiveCustomFields(entity: CustomFieldEntity, enabled = true) {
  return useQuery({
    queryKey: customFieldKeys.active(entity),
    queryFn: () => customFieldsApi.active(entity),
    enabled,
    staleTime: 60_000,
  });
}

export function useSystemFields(entity: CustomFieldEntity, enabled = true) {
  return useQuery({
    queryKey: customFieldKeys.system(entity),
    queryFn: () => customFieldsApi.systemFields(entity),
    enabled,
    staleTime: 60_000,
  });
}

export interface SystemFieldFlags {
  /** False when System Fields hides the field (unknown keys and loading: shown). */
  show: (key: string) => boolean;
  required: (key: string) => boolean;
}

/** Visibility / required switches of the built-in optional fields of an entity. */
export function useSystemFieldFlags(entity: CustomFieldEntity): SystemFieldFlags {
  const { data } = useSystemFields(entity);
  const show = useCallback(
    (key: string) => data?.fields.find((f) => f.key === key)?.is_enabled ?? true,
    [data],
  );
  const required = useCallback(
    (key: string) => data?.fields.find((f) => f.key === key)?.is_required ?? false,
    [data],
  );
  return { show, required };
}

function useInvalidate() {
  const qc = useQueryClient();
  return (key: readonly unknown[]) => qc.invalidateQueries({ queryKey: key });
}

export function useCustomFieldMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: fn, onSuccess: () => invalidate(customFieldKeys.all) });
}

export function useProfileSettings() {
  return useQuery({
    queryKey: customFieldKeys.profileSettings(),
    queryFn: customFieldsApi.profileSettings,
  });
}

export function useProfileRequests(p: ProfileRequestListParams) {
  return useQuery({
    queryKey: customFieldKeys.requestList(p),
    queryFn: () => customFieldsApi.requests(p),
    placeholderData: keepPreviousData,
  });
}

export function usePortalProfileUpdate(studentId: number) {
  return useQuery({
    queryKey: customFieldKeys.portal(studentId),
    queryFn: () => customFieldsApi.portalInfo(studentId),
  });
}

/** Portal edit: refreshes the edit info and the read-only profile (portal feature keys). */
export function usePortalProfileMutation<TVars, TResult = unknown>(
  studentId: number,
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    meta: { silentError: true },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: customFieldKeys.portal(studentId) });
      await qc.invalidateQueries({ queryKey: ["portal"] });
    },
  });
}
