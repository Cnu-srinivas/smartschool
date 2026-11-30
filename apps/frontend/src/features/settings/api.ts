import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import type { ModuleKey, PortalFeatureKey } from "@/config/resources";
import { api } from "@/lib/api-client";

import type {
  AttendanceMode,
  ModuleSettings,
  ModulesUpdate,
  PublicSettings,
  SchoolSettings,
  SettingsUpdate,
} from "./schemas";

export const settingsKeys = {
  all: ["settings"] as const,
  detail: () => [...settingsKeys.all, "detail"] as const,
  public: () => [...settingsKeys.all, "public"] as const,
  modules: () => [...settingsKeys.all, "modules"] as const,
};

export const settingsApi = {
  get: () => api.get<SchoolSettings>("/settings"),
  getPublic: () =>
    api.get<PublicSettings>("/settings/public", { anonymous: true, skipAuthRefresh: true }),
  getModules: () => api.get<ModuleSettings>("/settings/modules"),
  update: (body: SettingsUpdate) => api.put<SchoolSettings>("/settings", body),
  updateModules: (body: ModulesUpdate) => api.put<SchoolSettings>("/settings/modules", body),
  uploadLogo: (file: File) => api.upload<SchoolSettings>("/settings/logo", file),
};

/** Full settings (general_setting:view). */
export function useSchoolSettings(enabled = true) {
  return useQuery({ queryKey: settingsKeys.detail(), queryFn: settingsApi.get, enabled });
}

/** Module toggles + portal features (module_setting:view). */
export function useModuleSettings(enabled = true) {
  return useQuery({ queryKey: settingsKeys.modules(), queryFn: settingsApi.getModules, enabled });
}

/** Branding + formatting; no auth needed. Cached for 5 minutes. */
export function usePublicSettings() {
  return useQuery({
    queryKey: settingsKeys.public(),
    queryFn: settingsApi.getPublic,
    staleTime: 5 * 60_000,
  });
}

function useOnSettingsSaved() {
  const queryClient = useQueryClient();
  return (data: SchoolSettings) => {
    queryClient.setQueryData(settingsKeys.detail(), data);
    void queryClient.invalidateQueries({ queryKey: settingsKeys.public() });
    void queryClient.invalidateQueries({ queryKey: settingsKeys.modules() });
  };
}

export function useUpdateSettings() {
  const onSaved = useOnSettingsSaved();
  return useMutation({ mutationFn: settingsApi.update, onSuccess: onSaved });
}

export function useUpdateModules() {
  const onSaved = useOnSettingsSaved();
  return useMutation({ mutationFn: settingsApi.updateModules, onSuccess: onSaved });
}

export function useUploadLogo() {
  const onSaved = useOnSettingsSaved();
  return useMutation({ mutationFn: settingsApi.uploadLogo, onSuccess: onSaved });
}

export interface FeatureFlags {
  modules: Partial<Record<ModuleKey, boolean>> | undefined;
  attendanceMode: AttendanceMode;
  studentPortal: Partial<Record<PortalFeatureKey, boolean>> | undefined;
  parentPortal: Partial<Record<PortalFeatureKey, boolean>> | undefined;
}

/**
 * Module toggles, attendance mode and portal features, from the public settings (served to
 * everyone, no permission needed). Missing values (still loading) mean "enabled".
 */
export function useFeatureFlags(): FeatureFlags {
  const { data } = usePublicSettings();
  return {
    modules: data?.modules,
    attendanceMode: data?.attendance_mode ?? "daily",
    studentPortal: data?.student_portal,
    parentPortal: data?.parent_portal,
  };
}

/** Module toggle lookup; unknown/missing modules count as enabled. */
export function useModuleEnabled(): (module: ModuleKey) => boolean {
  const { modules } = useFeatureFlags();
  return useCallback((module: ModuleKey) => modules?.[module] !== false, [modules]);
}
