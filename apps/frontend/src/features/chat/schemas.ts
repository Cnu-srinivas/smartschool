import { z } from "zod";

/* Mirrors apps/backend/app/modules/chat/schemas.py. */

export type ChatUserKind = "staff" | "student" | "parent";
export type ChatConversationKind = "direct" | "group";

/** ChatSettingsRead */
export interface ChatSettings {
  staff_student_enabled: boolean;
  staff_parent_enabled: boolean;
  portal_can_start: boolean;
  poll_interval_seconds: number;
  poll_max_interval_seconds: number;
}

export type ChatSettingsUpdate = Partial<
  Pick<ChatSettings, "staff_student_enabled" | "staff_parent_enabled" | "portal_can_start">
>;

/** ChatPerson */
export interface ChatPerson {
  user_id: number;
  name: string;
  kind: ChatUserKind;
  detail: string | null;
}

export interface ChatFile {
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
  url: string | null;
}

/** ChatMessageRead: `body` is plain text (render it as text, never as HTML). */
export interface ChatMessage {
  id: number;
  conversation_id: number;
  sender: ChatPerson;
  is_mine: boolean;
  body: string;
  attachment: ChatFile | null;
  created_at: string;
}

/** ChatConversationRead */
export interface ChatConversation {
  id: number;
  kind: ChatConversationKind;
  title: string;
  participants: ChatPerson[];
  last_message: ChatMessage | null;
  last_message_at: string | null;
  unread_count: number;
  can_send: boolean;
  created_at: string;
}

export interface ChatReadResult {
  conversation_id: number;
  last_read_message_id: number | null;
  unread_count: number;
}

export interface ChatUnreadCount {
  total: number;
  conversations: number;
}

/** ChatUpdates: the poll response. */
export interface ChatUpdates {
  cursor: number;
  conversations: ChatConversation[];
  unread_total: number;
  poll_interval_seconds: number;
  poll_max_interval_seconds: number;
}

export const MAX_MESSAGE = 4000;

export const groupFormSchema = z.object({
  title: z.string().trim().min(1, "required").max(120, "too_long"),
  user_ids: z.array(z.number().int().positive()).min(1, "required").max(30),
});
export type GroupFormValues = z.infer<typeof groupFormSchema>;
