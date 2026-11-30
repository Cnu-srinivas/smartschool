import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  ChatConversation,
  ChatFile,
  ChatMessage,
  ChatPerson,
  ChatReadResult,
  ChatSettings,
  ChatSettingsUpdate,
  ChatUnreadCount,
  ChatUpdates,
  ChatUserKind,
} from "./schemas";

/** Staff use `/chat`, students and parents `/portal/chat` (same endpoints and shapes). */
export type ChatBase = "/chat" | "/portal/chat";

export const chatKeys = {
  all: (base: ChatBase) => ["chat", base] as const,
  settings: (base: ChatBase) => [...chatKeys.all(base), "settings"] as const,
  conversations: (base: ChatBase) => [...chatKeys.all(base), "conversations"] as const,
  conversationList: (base: ChatBase, p: ListParams) =>
    [...chatKeys.conversations(base), "list", p] as const,
  conversation: (base: ChatBase, id: number) =>
    [...chatKeys.conversations(base), "detail", id] as const,
  messages: (base: ChatBase, id: number) => [...chatKeys.all(base), "messages", id] as const,
  contacts: (base: ChatBase, kind: ChatUserKind, q: string) =>
    [...chatKeys.all(base), "contacts", kind, q] as const,
  unread: (base: ChatBase) => [...chatKeys.all(base), "unread"] as const,
};

export function chatApi(base: ChatBase) {
  return {
    settings: () => api.get<ChatSettings>(`${base}/settings`),
    updateSettings: (body: ChatSettingsUpdate) => api.put<ChatSettings>("/chat/settings", body),
    contacts: (kind: ChatUserKind, q: string) =>
      api.get<Page<ChatPerson>>(`${base}/contacts`, {
        query: { kind, q: q || undefined, size: 50 },
      }),
    conversations: (p: ListParams) =>
      api.get<Page<ChatConversation>>(`${base}/conversations`, { query: { ...p } }),
    conversation: (id: number) => api.get<ChatConversation>(`${base}/conversations/${id}`),
    openDirect: (userId: number) =>
      api.post<ChatConversation>(`${base}/conversations`, { user_id: userId }),
    createGroup: (body: { title: string; user_ids: number[] }) =>
      api.post<ChatConversation>("/chat/groups", body),
    messages: (id: number, query: { after_id?: number; before_id?: number; limit?: number }) =>
      api.get<Page<ChatMessage>>(`${base}/conversations/${id}/messages`, { query }),
    send: (id: number, body: { body: string; attachment_file_id: number | null }) =>
      api.post<ChatMessage>(`${base}/conversations/${id}/messages`, body),
    markRead: (id: number, lastMessageId?: number) =>
      api.post<ChatReadResult>(`${base}/conversations/${id}/read`, {
        last_message_id: lastMessageId ?? null,
      }),
    unread: () => api.get<ChatUnreadCount>(`${base}/unread-count`),
    updates: (since: number) => api.get<ChatUpdates>(`${base}/updates`, { query: { since } }),
    upload: (file: File) => api.upload<ChatFile>(`${base}/attachments`, file),
  };
}

export function useChatSettings(base: ChatBase) {
  return useQuery({
    queryKey: chatKeys.settings(base),
    queryFn: () => chatApi(base).settings(),
    staleTime: 60_000,
  });
}

export function useConversations(base: ChatBase) {
  const params = { page: 1, size: 100 };
  return useQuery({
    queryKey: chatKeys.conversationList(base, params),
    queryFn: () => chatApi(base).conversations(params),
    placeholderData: keepPreviousData,
  });
}

export function useContacts(base: ChatBase, kind: ChatUserKind, q: string, enabled: boolean) {
  return useQuery({
    queryKey: chatKeys.contacts(base, kind, q),
    queryFn: () => chatApi(base).contacts(kind, q),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useChatUnread(base: ChatBase, enabled = true) {
  return useQuery({
    queryKey: chatKeys.unread(base),
    queryFn: () => chatApi(base).unread(),
    refetchInterval: 30_000,
    enabled,
  });
}

export function useChatMutations(base: ChatBase) {
  const qc = useQueryClient();
  const refreshList = () => qc.invalidateQueries({ queryKey: chatKeys.conversations(base) });
  return {
    openDirect: useMutation({
      mutationFn: (userId: number) => chatApi(base).openDirect(userId),
      onSuccess: () => void refreshList(),
    }),
    createGroup: useMutation({
      mutationFn: (body: { title: string; user_ids: number[] }) => chatApi(base).createGroup(body),
      onSuccess: () => void refreshList(),
    }),
    send: useMutation({
      mutationFn: (v: { id: number; body: string; attachment_file_id: number | null }) =>
        chatApi(base).send(v.id, { body: v.body, attachment_file_id: v.attachment_file_id }),
      onSuccess: () => void refreshList(),
    }),
    markRead: useMutation({
      mutationFn: (v: { id: number; lastMessageId?: number }) =>
        chatApi(base).markRead(v.id, v.lastMessageId),
      onSuccess: () => {
        void refreshList();
        void qc.invalidateQueries({ queryKey: chatKeys.unread(base) });
      },
      meta: { silentError: true },
    }),
    updateSettings: useMutation({
      mutationFn: (body: ChatSettingsUpdate) => chatApi(base).updateSettings(body),
      onSuccess: (settings) => qc.setQueryData(chatKeys.settings(base), settings),
    }),
    upload: useMutation({ mutationFn: (file: File) => chatApi(base).upload(file) }),
  };
}
