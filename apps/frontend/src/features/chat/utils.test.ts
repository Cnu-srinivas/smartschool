import { describe, expect, it } from "vitest";

import type { ChatConversation, ChatMessage } from "./schemas";
import {
  filterConversations,
  initials,
  lastMessageId,
  mergeMessages,
  nextPollDelay,
} from "./utils";

const message = (id: number): ChatMessage => ({
  id,
  conversation_id: 1,
  sender: { user_id: 1, name: "A", kind: "staff", detail: null },
  is_mine: false,
  body: `m${id}`,
  attachment: null,
  created_at: "2026-01-01T00:00:00Z",
});

describe("chat polling back-off", () => {
  const base = { base: 5, max: 30, hidden: false };
  it("backs off while idle, up to the maximum", () => {
    expect(nextPollDelay({ ...base, current: 5, hadActivity: false })).toBe(7.5);
    expect(nextPollDelay({ ...base, current: 25, hadActivity: false })).toBe(30);
    expect(nextPollDelay({ ...base, current: 30, hadActivity: false })).toBe(30);
  });
  it("resets on activity and slows down in hidden tabs", () => {
    expect(nextPollDelay({ ...base, current: 30, hadActivity: true })).toBe(5);
    expect(nextPollDelay({ ...base, current: 5, hadActivity: true, hidden: true })).toBe(30);
  });
});

describe("chat helpers", () => {
  it("merges messages without duplicates, in id order", () => {
    const merged = mergeMessages([message(1), message(3)], [message(3), message(2), message(4)]);
    expect(merged.map((m) => m.id)).toEqual([1, 2, 3, 4]);
    expect(lastMessageId(merged)).toBe(4);
    expect(lastMessageId([])).toBeNull();
  });

  it("filters conversations by title or participant", () => {
    const conversation = (id: number, title: string, names: string[]): ChatConversation => ({
      id,
      kind: "direct",
      title,
      participants: names.map((name, i) => ({ user_id: i, name, kind: "staff", detail: null })),
      last_message: null,
      last_message_at: null,
      unread_count: 0,
      can_send: true,
      created_at: "2026-01-01T00:00:00Z",
    });
    const list = [
      conversation(1, "Maria Garcia", ["Maria Garcia"]),
      conversation(2, "Teachers", ["Rahul"]),
    ];
    expect(filterConversations(list, "rah").map((c) => c.id)).toEqual([2]);
    expect(filterConversations(list, "  ").length).toBe(2);
  });

  it("builds initials", () => {
    expect(initials("Maria del Garcia")).toBe("MG");
    expect(initials("aisha")).toBe("A");
    expect(initials("")).toBe("?");
  });
});
