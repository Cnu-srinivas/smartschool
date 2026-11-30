import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { MessageResponse, Page } from "@/lib/api-types";
import { useAuth } from "@/lib/auth/auth-provider";

import type {
  ActiveCurrencies,
  Backup,
  BackupListParams,
  BackupSettings,
  BackupSettingsUpdate,
  Currency,
  CurrencyListParams,
  CurrencyUpdate,
  EmailSettings,
  EmailSettingsUpdate,
  EnabledLanguages,
  Language,
  LanguageCreate,
  LanguageListParams,
  LanguagePreference,
  LanguageUpdate,
  MessagingTestResult,
  OverrideListParams,
  PrintKind,
  PrintTemplate,
  PrintTemplateUpdate,
  PurgeResult,
  RestoreCommand,
  SmsSettings,
  SmsSettingsUpdate,
  TranslationOverride,
  TranslationOverrideUpsert,
  UploadCategory,
  UploadRule,
  UploadRuleUpdate,
  UserLogEntry,
  UserLogFilters,
  UserLogListParams,
  UserLogSettings,
} from "./schemas";

/* ------------------------------------ Keys ------------------------------------ */

export const systemConfigKeys = {
  all: ["system-config"] as const,
  email: () => [...systemConfigKeys.all, "email"] as const,
  sms: () => [...systemConfigKeys.all, "sms"] as const,
  printTemplates: () => [...systemConfigKeys.all, "print-templates"] as const,
  currencies: () => [...systemConfigKeys.all, "currencies"] as const,
  currencyList: (params: CurrencyListParams) =>
    [...systemConfigKeys.currencies(), "list", params] as const,
  activeCurrencies: () => [...systemConfigKeys.currencies(), "active"] as const,
  uploadRules: () => [...systemConfigKeys.all, "upload-rules"] as const,
  languages: () => [...systemConfigKeys.all, "languages"] as const,
  languageList: (params: LanguageListParams) =>
    [...systemConfigKeys.languages(), "list", params] as const,
  enabledLanguages: () => [...systemConfigKeys.languages(), "enabled"] as const,
  overrides: (languageId: number) =>
    [...systemConfigKeys.languages(), "overrides", languageId] as const,
  overrideList: (languageId: number, params: OverrideListParams) =>
    [...systemConfigKeys.overrides(languageId), params] as const,
  myLanguage: () => [...systemConfigKeys.languages(), "me"] as const,
  backups: () => [...systemConfigKeys.all, "backups"] as const,
  backupList: (params: BackupListParams) =>
    [...systemConfigKeys.backups(), "list", params] as const,
  backupSettings: () => [...systemConfigKeys.backups(), "settings"] as const,
  userLogs: () => [...systemConfigKeys.all, "user-logs"] as const,
  userLogList: (params: UserLogListParams) =>
    [...systemConfigKeys.userLogs(), "list", params] as const,
  userLogSettings: () => [...systemConfigKeys.userLogs(), "settings"] as const,
};

/* ----------------------------------- Fetchers ----------------------------------- */

export const systemConfigApi = {
  // Email / SMS
  getEmail: () => api.get<EmailSettings>("/email-settings"),
  updateEmail: (body: EmailSettingsUpdate) => api.put<EmailSettings>("/email-settings", body),
  testEmail: (to: string) => api.post<MessagingTestResult>("/email-settings/test", { to }),
  getSms: () => api.get<SmsSettings>("/sms-settings"),
  updateSms: (body: SmsSettingsUpdate) => api.put<SmsSettings>("/sms-settings", body),
  testSms: (body: { to: string; message?: string }) =>
    api.post<MessagingTestResult>("/sms-settings/test", body),
  // Print header / footer
  listPrintTemplates: () => api.get<PrintTemplate[]>("/print-templates"),
  updatePrintTemplate: (kind: PrintKind, body: PrintTemplateUpdate) =>
    api.put<PrintTemplate>(`/print-templates/${kind}`, body),
  uploadHeaderImage: (kind: PrintKind, file: File) =>
    api.upload<PrintTemplate>(`/print-templates/${kind}/header-image`, file),
  // Currencies
  listCurrencies: (params: CurrencyListParams) =>
    api.get<Page<Currency>>("/currencies", { query: { ...params } }),
  activeCurrencies: () => api.get<ActiveCurrencies>("/currencies/active"),
  updateCurrency: (id: number, body: CurrencyUpdate) =>
    api.patch<Currency>(`/currencies/${id}`, body),
  // File types
  listUploadRules: () => api.get<UploadRule[]>("/upload-rules"),
  updateUploadRule: (category: UploadCategory, body: UploadRuleUpdate) =>
    api.put<UploadRule>(`/upload-rules/${category}`, body),
  resetUploadRule: (category: UploadCategory) =>
    api.delete<UploadRule>(`/upload-rules/${category}`),
  // Languages
  listLanguages: (params: LanguageListParams) =>
    api.get<Page<Language>>("/languages", { query: { ...params } }),
  enabledLanguages: () =>
    api.get<EnabledLanguages>("/languages/enabled", { anonymous: true, skipAuthRefresh: true }),
  createLanguage: (body: LanguageCreate) => api.post<Language>("/languages", body),
  updateLanguage: (id: number, body: LanguageUpdate) =>
    api.patch<Language>(`/languages/${id}`, body),
  deleteLanguage: (id: number) => api.delete(`/languages/${id}`),
  setDefaultLanguage: (code: string) => api.put<Language>("/languages/default", { code }),
  listOverrides: (languageId: number, params: OverrideListParams) =>
    api.get<Page<TranslationOverride>>(`/languages/${languageId}/overrides`, {
      query: { ...params },
    }),
  upsertOverride: (languageId: number, body: TranslationOverrideUpsert) =>
    api.put<TranslationOverride>(`/languages/${languageId}/overrides`, body),
  deleteOverride: (languageId: number, overrideId: number) =>
    api.delete(`/languages/${languageId}/overrides/${overrideId}`),
  clearOverrides: (languageId: number) =>
    api.delete<MessageResponse>(`/languages/${languageId}/overrides`),
  myLanguage: () => api.get<LanguagePreference>("/languages/me"),
  setMyLanguage: (locale: string | null) =>
    api.put<LanguagePreference>("/languages/me", { locale }),
  // Backups
  listBackups: (params: BackupListParams) =>
    api.get<Page<Backup>>("/backups", { query: { ...params } }),
  createBackup: () => api.post<Backup>("/backups"),
  deleteBackup: (id: number) => api.delete(`/backups/${id}`),
  downloadBackup: (backup: Backup) =>
    api.download(`/backups/${backup.id}/download`, backup.filename),
  restoreCommand: (id: number) => api.get<RestoreCommand>(`/backups/${id}/restore-command`),
  getBackupSettings: () => api.get<BackupSettings>("/backups/settings"),
  updateBackupSettings: (body: BackupSettingsUpdate) =>
    api.put<BackupSettings>("/backups/settings", body),
  // User log
  listUserLogs: (params: UserLogListParams) =>
    api.get<Page<UserLogEntry>>("/user-logs", { query: { ...params } }),
  exportUserLogs: (filters: UserLogFilters & { q?: string }) =>
    api.download("/user-logs/export", "user-log.csv", { query: { ...filters } }),
  getUserLogSettings: () => api.get<UserLogSettings>("/user-logs/settings"),
  updateUserLogSettings: (retention_days: number) =>
    api.put<UserLogSettings>("/user-logs/settings", { retention_days }),
  purgeUserLogs: (older_than_days: number) =>
    api.post<PurgeResult>("/user-logs/purge", { older_than_days }),
};

/* ------------------------------------ Hooks ------------------------------------ */

/** Mutation that invalidates the given query keys on success. */
function useInvalidatingMutation<TVars, TData>(
  mutationFn: (vars: TVars) => Promise<TData>,
  keys: readonly (readonly unknown[])[],
  options: { silentError?: boolean } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    meta: options.silentError ? { silentError: true } : undefined,
    onSuccess: () => {
      for (const key of keys) void qc.invalidateQueries({ queryKey: key });
    },
  });
}

// Email / SMS

export function useEmailSettings() {
  return useQuery({ queryKey: systemConfigKeys.email(), queryFn: systemConfigApi.getEmail });
}

export function useUpdateEmailSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: systemConfigApi.updateEmail,
    onSuccess: (data) => qc.setQueryData(systemConfigKeys.email(), data),
  });
}

export function useTestEmail() {
  return useMutation({ mutationFn: systemConfigApi.testEmail });
}

export function useSmsSettings() {
  return useQuery({ queryKey: systemConfigKeys.sms(), queryFn: systemConfigApi.getSms });
}

export function useUpdateSmsSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: systemConfigApi.updateSms,
    onSuccess: (data) => qc.setQueryData(systemConfigKeys.sms(), data),
  });
}

export function useTestSms() {
  return useMutation({ mutationFn: systemConfigApi.testSms });
}

// Print templates

export function usePrintTemplates() {
  return useQuery({
    queryKey: systemConfigKeys.printTemplates(),
    queryFn: systemConfigApi.listPrintTemplates,
  });
}

export function useUpdatePrintTemplate() {
  return useInvalidatingMutation(
    ({ kind, body }: { kind: PrintKind; body: PrintTemplateUpdate }) =>
      systemConfigApi.updatePrintTemplate(kind, body),
    [systemConfigKeys.printTemplates()],
  );
}

export function useUploadHeaderImage() {
  return useInvalidatingMutation(
    ({ kind, file }: { kind: PrintKind; file: File }) =>
      systemConfigApi.uploadHeaderImage(kind, file),
    [systemConfigKeys.printTemplates()],
  );
}

// Currencies

export function useCurrencies(params: CurrencyListParams) {
  return useQuery({
    queryKey: systemConfigKeys.currencyList(params),
    queryFn: () => systemConfigApi.listCurrencies(params),
    placeholderData: keepPreviousData,
  });
}

export function useUpdateCurrency() {
  return useInvalidatingMutation(
    ({ id, body }: { id: number; body: CurrencyUpdate }) =>
      systemConfigApi.updateCurrency(id, body),
    [systemConfigKeys.currencies()],
  );
}

// Upload rules

export function useUploadRules() {
  return useQuery({
    queryKey: systemConfigKeys.uploadRules(),
    queryFn: systemConfigApi.listUploadRules,
  });
}

export function useUpdateUploadRule() {
  return useInvalidatingMutation(
    ({ category, body }: { category: UploadCategory; body: UploadRuleUpdate }) =>
      systemConfigApi.updateUploadRule(category, body),
    [systemConfigKeys.uploadRules()],
  );
}

export function useResetUploadRule() {
  return useInvalidatingMutation(systemConfigApi.resetUploadRule, [systemConfigKeys.uploadRules()]);
}

// Languages

export function useLanguages(params: LanguageListParams) {
  return useQuery({
    queryKey: systemConfigKeys.languageList(params),
    queryFn: () => systemConfigApi.listLanguages(params),
    placeholderData: keepPreviousData,
  });
}

/** Public list for the switchers (no auth). Cached for a minute like the API. */
export function useEnabledLanguages() {
  return useQuery({
    queryKey: systemConfigKeys.enabledLanguages(),
    queryFn: systemConfigApi.enabledLanguages,
    staleTime: 60_000,
    retry: false,
  });
}

export function useLanguageMutation<TVars, TData>(mutationFn: (vars: TVars) => Promise<TData>) {
  return useInvalidatingMutation(mutationFn, [systemConfigKeys.languages()]);
}

export function useOverrides(languageId: number | null, params: OverrideListParams) {
  return useQuery({
    queryKey: systemConfigKeys.overrideList(languageId ?? 0, params),
    queryFn: () => systemConfigApi.listOverrides(languageId ?? 0, params),
    enabled: languageId !== null,
    placeholderData: keepPreviousData,
  });
}

/** All overrides of a language (the editor merges them with the bundled keys). */
export function useAllOverrides(languageId: number | null) {
  return useQuery({
    queryKey: [...systemConfigKeys.overrides(languageId ?? 0), "all"] as const,
    queryFn: async () => {
      const items: TranslationOverride[] = [];
      for (let page = 1; page <= 50; page += 1) {
        const result = await systemConfigApi.listOverrides(languageId ?? 0, { page, size: 200 });
        items.push(...result.items);
        if (items.length >= result.total || result.items.length === 0) break;
      }
      return items;
    },
    enabled: languageId !== null,
  });
}

/** The signed-in user's language preference (null when signed out). */
export function useMyLanguage() {
  const { status } = useAuth();
  return useQuery({
    queryKey: systemConfigKeys.myLanguage(),
    queryFn: systemConfigApi.myLanguage,
    enabled: status === "authenticated",
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useSetMyLanguage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: systemConfigApi.setMyLanguage,
    onSuccess: (data) => qc.setQueryData(systemConfigKeys.myLanguage(), data),
  });
}

// Backups

export function useBackups(params: BackupListParams, refetchWhileRunning = false) {
  return useQuery({
    queryKey: systemConfigKeys.backupList(params),
    queryFn: () => systemConfigApi.listBackups(params),
    placeholderData: keepPreviousData,
    refetchInterval: refetchWhileRunning ? 3000 : false,
  });
}

export function useBackupSettings() {
  return useQuery({
    queryKey: systemConfigKeys.backupSettings(),
    queryFn: systemConfigApi.getBackupSettings,
  });
}

export function useRestoreCommand(backupId: number | null) {
  return useQuery({
    queryKey: [...systemConfigKeys.backups(), "restore-command", backupId] as const,
    queryFn: () => systemConfigApi.restoreCommand(backupId ?? 0),
    enabled: backupId !== null,
  });
}

export function useBackupMutation<TVars, TData>(mutationFn: (vars: TVars) => Promise<TData>) {
  return useInvalidatingMutation(mutationFn, [systemConfigKeys.backups()]);
}

// User log

export function useUserLogs(params: UserLogListParams) {
  return useQuery({
    queryKey: systemConfigKeys.userLogList(params),
    queryFn: () => systemConfigApi.listUserLogs(params),
    placeholderData: keepPreviousData,
  });
}

export function useUserLogSettings() {
  return useQuery({
    queryKey: systemConfigKeys.userLogSettings(),
    queryFn: systemConfigApi.getUserLogSettings,
  });
}

export function useUserLogMutation<TVars, TData>(mutationFn: (vars: TVars) => Promise<TData>) {
  return useInvalidatingMutation(mutationFn, [systemConfigKeys.userLogs()]);
}
