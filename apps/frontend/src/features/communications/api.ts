import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { FileMeta } from "@/features/files/schemas";
import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  AppNotification,
  Audience,
  AudiencePreview,
  AudienceSearchResult,
  ClassSectionOption,
  ComposeRequest,
  ComposeResult,
  CredentialUser,
  CredentialUserListParams,
  EventSettings,
  LoginCredentialsResult,
  MessageLog,
  MessageLogListParams,
  Notice,
  NoticeBody,
  NoticeListParams,
  NotificationEvent,
  ResendResult,
  RoleOption,
  ScheduledListParams,
  ScheduledMessage,
  SendChannel,
  Template,
  TemplateChannel,
  TemplatePreview,
  TemplatePreviewRequest,
} from "./schemas";

const BASE = "/communications";

export const commsKeys = {
  all: ["communications"] as const,
  events: () => [...commsKeys.all, "events"] as const,
  eventTemplates: (channel: TemplateChannel) =>
    [...commsKeys.all, "event-templates", channel] as const,
  customTemplates: (channel: TemplateChannel, params: ListParams) =>
    [...commsKeys.all, "custom-templates", channel, params] as const,
  customTemplatesAll: () => [...commsKeys.all, "custom-templates"] as const,
  classSections: () => [...commsKeys.all, "class-sections"] as const,
  roles: () => [...commsKeys.all, "roles"] as const,
  search: (q: string) => [...commsKeys.all, "search", q] as const,
  scheduled: () => [...commsKeys.all, "scheduled"] as const,
  scheduledList: (params: ScheduledListParams) => [...commsKeys.scheduled(), params] as const,
  logs: () => [...commsKeys.all, "logs"] as const,
  logList: (params: MessageLogListParams) => [...commsKeys.logs(), params] as const,
  credentialUsers: (params: CredentialUserListParams) =>
    [...commsKeys.all, "credential-users", params] as const,
};

export const noticeKeys = {
  all: ["notices"] as const,
  lists: () => [...noticeKeys.all, "list"] as const,
  list: (params: NoticeListParams) => [...noticeKeys.lists(), params] as const,
  feed: (params: ListParams) => [...noticeKeys.all, "feed", params] as const,
};

export const notificationKeys = {
  all: ["notifications"] as const,
  list: (params: ListParams & { unread_only?: boolean }) =>
    [...notificationKeys.all, "list", params] as const,
  unread: () => [...notificationKeys.all, "unread"] as const,
};

export const commsApi = {
  events: () => api.get<NotificationEvent[]>(`${BASE}/events`),
  updateEventSettings: (key: string, body: Partial<EventSettings>) =>
    api.put<NotificationEvent>(`${BASE}/events/${key}/settings`, body),
  eventTemplates: (channel: TemplateChannel) =>
    api.get<Template[]>(`${BASE}/templates/events`, { query: { channel } }),
  updateEventTemplate: (
    key: string,
    channel: TemplateChannel,
    body: { subject?: string | null; body: string; provider_template_id?: string | null },
  ) => api.put<Template>(`${BASE}/templates/events/${key}/${channel}`, body),
  resetEventTemplate: (key: string, channel: TemplateChannel) =>
    api.delete<Template>(`${BASE}/templates/events/${key}/${channel}`),
  customTemplates: (channel: TemplateChannel, params: ListParams) =>
    api.get<Page<Template>>(`${BASE}/templates`, { query: { ...params, channel } }),
  createTemplate: (body: {
    channel: TemplateChannel;
    name: string;
    subject?: string | null;
    body: string;
    provider_template_id?: string | null;
  }) => api.post<Template>(`${BASE}/templates`, body),
  updateTemplate: (
    id: number,
    body: {
      name?: string;
      subject?: string | null;
      body?: string;
      provider_template_id?: string | null;
    },
  ) => api.patch<Template>(`${BASE}/templates/${id}`, body),
  deleteTemplate: (id: number) => api.delete(`${BASE}/templates/${id}`),
  preview: (body: TemplatePreviewRequest, signal?: AbortSignal) =>
    api.post<TemplatePreview>(`${BASE}/templates/preview`, body, { signal }),
  classSections: () => api.get<ClassSectionOption[]>(`${BASE}/audience/class-sections`),
  roles: () => api.get<RoleOption[]>(`${BASE}/audience/roles`),
  search: (q: string, signal?: AbortSignal) =>
    api.get<AudienceSearchResult[]>(`${BASE}/audience/search`, { query: { q }, signal }),
  previewAudience: (audience: Audience) =>
    api.post<AudiencePreview>(`${BASE}/audience/preview`, { audience }),
  compose: (body: ComposeRequest) => api.post<ComposeResult>(`${BASE}/messages`, body),
  scheduled: (params: ScheduledListParams) =>
    api.get<Page<ScheduledMessage>>(`${BASE}/scheduled`, { query: { ...params } }),
  cancelScheduled: (id: number) => api.post<ScheduledMessage>(`${BASE}/scheduled/${id}/cancel`),
  logs: (params: MessageLogListParams) =>
    api.get<Page<MessageLog>>(`${BASE}/logs`, { query: { ...params } }),
  resend: (logIds: number[]) => api.post<ResendResult>(`${BASE}/logs/resend`, { log_ids: logIds }),
  credentialUsers: (params: CredentialUserListParams) =>
    api.get<Page<CredentialUser>>(`${BASE}/login-credentials/users`, { query: { ...params } }),
  sendCredentials: (body: { user_ids: number[]; channels: SendChannel[] }) =>
    api.post<LoginCredentialsResult>(`${BASE}/login-credentials`, body),
};

export const noticesApi = {
  list: (params: NoticeListParams) => api.get<Page<Notice>>("/notices", { query: { ...params } }),
  feed: (params: ListParams) => api.get<Page<Notice>>("/notices/feed", { query: { ...params } }),
  create: (body: NoticeBody) => api.post<Notice>("/notices", body),
  update: (id: number, body: Partial<NoticeBody>) => api.patch<Notice>(`/notices/${id}`, body),
  remove: (id: number) => api.delete(`/notices/${id}`),
  markRead: (id: number) => api.post<Notice>(`/notices/feed/${id}/read`),
  upload: (file: File) => api.upload<FileMeta>("/notices/attachments", file),
};

export const notificationsApi = {
  list: (params: ListParams & { unread_only?: boolean }) =>
    api.get<Page<AppNotification>>("/notifications", { query: { ...params } }),
  unreadCount: () => api.get<{ count: number }>("/notifications/unread-count"),
  markRead: (id: number) => api.post<AppNotification>(`/notifications/${id}/read`),
  markAllRead: () => api.post<{ updated: number }>("/notifications/read-all"),
};

/* ------------------------------ Events / templates ----------------------------- */

export function useNotificationEvents(enabled = true) {
  return useQuery({
    queryKey: commsKeys.events(),
    queryFn: commsApi.events,
    staleTime: 60_000,
    enabled,
  });
}

export function useUpdateEventSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key, body }: { key: string; body: Partial<EventSettings> }) =>
      commsApi.updateEventSettings(key, body),
    onSuccess: (event) =>
      qc.setQueryData<NotificationEvent[]>(commsKeys.events(), (old) =>
        old?.map((e) => (e.key === event.key ? event : e)),
      ),
  });
}

export function useEventTemplates(channel: TemplateChannel) {
  return useQuery({
    queryKey: commsKeys.eventTemplates(channel),
    queryFn: () => commsApi.eventTemplates(channel),
  });
}

function useInvalidateTemplates() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: commsKeys.all });
}

export function useSaveEventTemplate() {
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: (v: {
      key: string;
      channel: TemplateChannel;
      body: { subject?: string | null; body: string; provider_template_id?: string | null };
    }) => commsApi.updateEventTemplate(v.key, v.channel, v.body),
    onSuccess: invalidate,
  });
}

export function useResetEventTemplate() {
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: (v: { key: string; channel: TemplateChannel }) =>
      commsApi.resetEventTemplate(v.key, v.channel),
    onSuccess: invalidate,
  });
}

export function useCustomTemplates(channel: TemplateChannel, params: ListParams, enabled = true) {
  return useQuery({
    queryKey: commsKeys.customTemplates(channel, params),
    queryFn: () => commsApi.customTemplates(channel, params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useCreateTemplate() {
  const invalidate = useInvalidateTemplates();
  return useMutation({ mutationFn: commsApi.createTemplate, onSuccess: invalidate });
}

export function useUpdateTemplate() {
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: (v: { id: number; body: Parameters<typeof commsApi.updateTemplate>[1] }) =>
      commsApi.updateTemplate(v.id, v.body),
    onSuccess: invalidate,
  });
}

export function useDeleteTemplate() {
  const invalidate = useInvalidateTemplates();
  return useMutation({ mutationFn: commsApi.deleteTemplate, onSuccess: invalidate });
}

/* ------------------------------- Audience / compose ----------------------------- */

export function useClassSectionOptions() {
  return useQuery({
    queryKey: commsKeys.classSections(),
    queryFn: commsApi.classSections,
    staleTime: 5 * 60_000,
  });
}

export function useRoleOptions() {
  return useQuery({ queryKey: commsKeys.roles(), queryFn: commsApi.roles, staleTime: 5 * 60_000 });
}

export function usePeopleSearch(q: string) {
  return useQuery({
    queryKey: commsKeys.search(q),
    queryFn: ({ signal }) => commsApi.search(q, signal),
    enabled: q.trim().length >= 2,
    staleTime: 30_000,
  });
}

export function usePreviewAudience() {
  return useMutation({ mutationFn: commsApi.previewAudience, meta: { silentError: true } });
}

export function useCompose() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: commsApi.compose,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: commsKeys.scheduled() });
      void qc.invalidateQueries({ queryKey: commsKeys.logs() });
    },
  });
}

/* ----------------------------------- Scheduled --------------------------------- */

export function useScheduledMessages(params: ScheduledListParams) {
  return useQuery({
    queryKey: commsKeys.scheduledList(params),
    queryFn: () => commsApi.scheduled(params),
    placeholderData: keepPreviousData,
  });
}

export function useCancelScheduled() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: commsApi.cancelScheduled,
    onSuccess: () => qc.invalidateQueries({ queryKey: commsKeys.scheduled() }),
  });
}

/* -------------------------------------- Logs ----------------------------------- */

export function useMessageLogs(params: MessageLogListParams) {
  return useQuery({
    queryKey: commsKeys.logList(params),
    queryFn: () => commsApi.logs(params),
    placeholderData: keepPreviousData,
  });
}

export function useResend() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: commsApi.resend,
    onSuccess: () => qc.invalidateQueries({ queryKey: commsKeys.logs() }),
  });
}

/* ------------------------------- Login credentials ------------------------------ */

export function useCredentialUsers(params: CredentialUserListParams) {
  return useQuery({
    queryKey: commsKeys.credentialUsers(params),
    queryFn: () => commsApi.credentialUsers(params),
    placeholderData: keepPreviousData,
  });
}

export function useSendCredentials() {
  return useMutation({ mutationFn: commsApi.sendCredentials });
}

/* ------------------------------------ Notices ---------------------------------- */

export function useNotices(params: NoticeListParams) {
  return useQuery({
    queryKey: noticeKeys.list(params),
    queryFn: () => noticesApi.list(params),
    placeholderData: keepPreviousData,
  });
}

export function useNoticeFeed(params: ListParams) {
  return useQuery({
    queryKey: noticeKeys.feed(params),
    queryFn: () => noticesApi.feed(params),
    placeholderData: keepPreviousData,
  });
}

function useInvalidateNotices() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: noticeKeys.all });
}

export function useCreateNotice() {
  const invalidate = useInvalidateNotices();
  return useMutation({ mutationFn: noticesApi.create, onSuccess: invalidate });
}

export function useUpdateNotice() {
  const invalidate = useInvalidateNotices();
  return useMutation({
    mutationFn: (v: { id: number; body: Partial<NoticeBody> }) => noticesApi.update(v.id, v.body),
    onSuccess: invalidate,
  });
}

export function useDeleteNotice() {
  const invalidate = useInvalidateNotices();
  return useMutation({ mutationFn: noticesApi.remove, onSuccess: invalidate });
}

export function useMarkNoticeRead() {
  const invalidate = useInvalidateNotices();
  return useMutation({
    mutationFn: noticesApi.markRead,
    onSuccess: invalidate,
    meta: { silentError: true },
  });
}

/* --------------------------------- Notifications ------------------------------- */

export function useUnreadNotificationCount() {
  return useQuery({
    queryKey: notificationKeys.unread(),
    queryFn: notificationsApi.unreadCount,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useNotifications(enabled: boolean) {
  const params = { page: 1, size: 10 };
  return useQuery({
    queryKey: notificationKeys.list(params),
    queryFn: () => notificationsApi.list(params),
    enabled,
  });
}

function useInvalidateNotifications() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: notificationKeys.all });
}

export function useMarkNotificationRead() {
  const invalidate = useInvalidateNotifications();
  return useMutation({ mutationFn: notificationsApi.markRead, onSuccess: invalidate });
}

export function useMarkAllNotificationsRead() {
  const invalidate = useInvalidateNotifications();
  return useMutation({ mutationFn: notificationsApi.markAllRead, onSuccess: invalidate });
}
