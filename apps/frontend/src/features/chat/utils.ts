import type { ChatConversation, ChatMessage } from "./schemas";

/**
 * Short-polling interval with back-off: start at `base` seconds; every idle poll (nothing new)
 * multiplies it by 1.5 up to `max`; any activity resets it to `base`. Hidden tabs poll at `max`.
 */
export function nextPollDelay({
  current,
  base,
  max,
  hadActivity,
  hidden,
}: {
  current: number;
  base: number;
  max: number;
  hadActivity: boolean;
  hidden: boolean;
}): number {
  if (hidden) return max;
  if (hadActivity) return base;
  return Math.min(max, Math.round(current * 1.5 * 10) / 10);
}

/** Merge newly fetched messages into the loaded list (dedupe by id, keep ascending order). */
export function mergeMessages(existing: readonly ChatMessage[], incoming: readonly ChatMessage[]) {
  const byId = new Map<number, ChatMessage>();
  for (const m of existing) byId.set(m.id, m);
  for (const m of incoming) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export function lastMessageId(messages: readonly ChatMessage[]): number | null {
  return messages.length > 0 ? (messages[messages.length - 1]?.id ?? null) : null;
}

/** Client-side filter of the conversation list by title or participant name. */
export function filterConversations(
  conversations: readonly ChatConversation[],
  term: string,
): ChatConversation[] {
  const q = term.trim().toLocaleLowerCase();
  if (!q) return [...conversations];
  return conversations.filter(
    (c) =>
      c.title.toLocaleLowerCase().includes(q) ||
      c.participants.some((p) => p.name.toLocaleLowerCase().includes(q)),
  );
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const first = parts[0]?.[0] ?? "?";
  const second = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return (first + second).toLocaleUpperCase();
}
