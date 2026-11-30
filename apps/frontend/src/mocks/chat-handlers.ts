/**
 * MSW handlers for chat (apps/backend/app/modules/chat): the same endpoints under `/chat`
 * (staff, `chat:view`) and `/portal/chat` (students/parents). Mirrors the participant check
 * (404 for conversations you are not in) and the "who may chat with whom" rules.
 */
import { http, delay } from "msw";

import type {
  ChatConversation,
  ChatMessage,
  ChatPerson,
  ChatSettings,
  ChatUserKind,
} from "@/features/chat/schemas";
import { env } from "@/lib/env";

import { db, toMe, tokens, type MockAccount } from "./db";
import { API, apiError, body, isoNow, json, newId, paginate, scoped } from "./module-kit";

const LATENCY_MS = env.NEXT_PUBLIC_API_MOCKING === "enabled" ? 150 : 0;

interface Conversation {
  id: number;
  kind: "direct" | "group";
  title: string | null;
  members: number[];
  created_at: string;
  read: Record<number, number>;
}

interface State {
  settings: ChatSettings;
  conversations: Conversation[];
  messages: (ChatMessage & { sender_id: number })[];
}

const state = scoped<State>((): State => ({
  settings: {
    staff_student_enabled: true,
    staff_parent_enabled: false,
    portal_can_start: true,
    poll_interval_seconds: 5,
    poll_max_interval_seconds: 30,
  },
  conversations: [
    { id: 1, kind: "direct", title: null, members: [1, 2], created_at: isoNow(), read: {} },
    { id: 2, kind: "direct", title: null, members: [2, 4], created_at: isoNow(), read: {} },
  ],
  messages: [],
}));

function seedMessages() {
  const s = state();
  if (s.messages.length > 0) return;
  const add = (conversation: number, sender: number, text: string) =>
    s.messages.push({
      id: newId(),
      conversation_id: conversation,
      sender_id: sender,
      sender: person(sender),
      is_mine: false,
      body: text,
      attachment: null,
      created_at: isoNow(),
    });
  add(1, 2, "Good morning! Are the Grade 5 report cards ready?");
  add(1, 1, "Almost, I will share them after lunch.");
  add(2, 2, "Aisha, remember to finish the maths quiz today.");
}

function kindOf(a: MockAccount): ChatUserKind {
  return a.user_type;
}

function person(userId: number): ChatPerson {
  const a = db.accounts.find((x) => x.id === userId);
  return {
    user_id: userId,
    name: a?.full_name ?? `#${userId}`,
    kind: a ? kindOf(a) : "staff",
    detail: a?.user_type === "parent" ? a.children.map((c) => c.full_name).join(", ") : null,
  };
}

function hasChat(a: MockAccount): boolean {
  if (a.user_type !== "staff") return true;
  const me = toMe(a);
  return Boolean(me.role?.is_superadmin) || me.permissions.includes("chat:view");
}

function pairAllowed(a: MockAccount, b: MockAccount): boolean {
  if (a.id === b.id) return false;
  const kinds = [kindOf(a), kindOf(b)];
  if (!kinds.includes("staff")) return false;
  const other = kinds.find((k) => k !== "staff") ?? "staff";
  if (other === "student") return state().settings.staff_student_enabled;
  if (other === "parent") return state().settings.staff_parent_enabled;
  return true;
}

function current(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

function toRead(c: Conversation, me: MockAccount): ChatConversation {
  const messages = state().messages.filter((m) => m.conversation_id === c.id);
  const last = messages[messages.length - 1];
  const others = c.members.filter((id) => id !== me.id);
  const unread = messages.filter(
    (m) => m.sender_id !== me.id && m.id > (c.read[me.id] ?? 0),
  ).length;
  const otherAccounts = others
    .map((id) => db.accounts.find((a) => a.id === id))
    .filter((a): a is MockAccount => a !== undefined);
  return {
    id: c.id,
    kind: c.kind,
    title: c.title ?? others.map((id) => person(id).name).join(", "),
    participants: c.members.map(person),
    last_message: last ? { ...last, is_mine: last.sender_id === me.id } : null,
    last_message_at: last?.created_at ?? null,
    unread_count: unread,
    can_send: c.kind === "group" || otherAccounts.every((o) => pairAllowed(me, o)),
    created_at: c.created_at,
  };
}

type Ctx = { request: Request; me: MockAccount; params: Record<string, string>; url: URL };

function handler(portal: boolean, fn: (ctx: Ctx) => Response | Promise<Response>) {
  return async ({
    request,
    params,
  }: {
    request: Request;
    params: Record<string, string | readonly string[] | undefined>;
  }) => {
    await delay(LATENCY_MS);
    const me = current(request);
    if (!me) return apiError(401, "unauthorized", "Authentication required");
    if (portal && me.user_type === "staff")
      return apiError(403, "permission_denied", "Portal only");
    if (!portal && (me.user_type !== "staff" || !hasChat(me)))
      return apiError(403, "permission_denied", "You do not have permission");
    seedMessages();
    const flat = Object.fromEntries(Object.entries(params).map(([k, v]) => [k, String(v)]));
    return fn({ request, me, params: flat, url: new URL(request.url) });
  };
}

function member(me: MockAccount, id: number) {
  return state().conversations.find((c) => c.id === id && c.members.includes(me.id)) ?? null;
}

function routes(base: string, portal: boolean) {
  const B = `${API}${base}`;
  return [
    http.get(
      `${B}/settings`,
      handler(portal, () => json(state().settings)),
    ),
    http.get(
      `${B}/contacts`,
      handler(portal, ({ me, url }) => {
        const kind = (url.searchParams.get("kind") ?? "staff") as ChatUserKind;
        if (portal && (kind !== "staff" || !state().settings.portal_can_start)) {
          return paginate([], url);
        }
        const people = db.accounts
          // The mock roles carry no chat:view, so every active account of the kind is listed.
          .filter((a) => a.id !== me.id && a.is_active && a.user_type === kind)
          .filter((a) => pairAllowed(me, a))
          .map((a) => person(a.id));
        return paginate(people, url, { searchFields: ["name"] });
      }),
    ),
    http.get(
      `${B}/conversations`,
      handler(portal, ({ me, url }) =>
        paginate(
          state()
            .conversations.filter((c) => c.members.includes(me.id))
            .map((c) => toRead(c, me)),
          url,
        ),
      ),
    ),
    http.post(
      `${B}/conversations`,
      handler(portal, async ({ request, me }) => {
        const { user_id } = await body<{ user_id: number }>(request);
        const other = db.accounts.find((a) => a.id === user_id);
        if (!other) return apiError(404, "not_found", "User not found");
        if (!pairAllowed(me, other) || (portal && !state().settings.portal_can_start))
          return apiError(403, "chat_not_allowed", "You cannot chat with this person");
        const existing = state().conversations.find(
          (c) => c.kind === "direct" && c.members.includes(me.id) && c.members.includes(other.id),
        );
        if (existing) return json(toRead(existing, me));
        const conversation: Conversation = {
          id: newId(),
          kind: "direct",
          title: null,
          members: [me.id, other.id],
          created_at: isoNow(),
          read: {},
        };
        state().conversations.unshift(conversation);
        return json(toRead(conversation, me), 201);
      }),
    ),
    http.get(
      `${B}/conversations/:id`,
      handler(portal, ({ me, params }) => {
        const c = member(me, Number(params.id));
        return c ? json(toRead(c, me)) : apiError(404, "not_found", "Conversation not found");
      }),
    ),
    http.get(
      `${B}/conversations/:id/messages`,
      handler(portal, ({ me, params, url }) => {
        const c = member(me, Number(params.id));
        if (!c) return apiError(404, "not_found", "Conversation not found");
        const after = Number(url.searchParams.get("after_id") ?? -1);
        const before = Number(url.searchParams.get("before_id") ?? Infinity);
        const limit = Number(url.searchParams.get("limit") ?? 50);
        const all = state().messages.filter((m) => m.conversation_id === c.id);
        const rows =
          after >= 0
            ? all.filter((m) => m.id > after).slice(0, limit)
            : all.filter((m) => m.id < before).slice(-limit);
        return json({
          items: rows.map(({ sender_id, ...m }) => ({ ...m, is_mine: sender_id === me.id })),
          total: all.length,
          page: 1,
          size: limit,
          pages: 1,
        });
      }),
    ),
    http.post(
      `${B}/conversations/:id/messages`,
      handler(portal, async ({ request, me, params }) => {
        const c = member(me, Number(params.id));
        if (!c) return apiError(404, "not_found", "Conversation not found");
        if (!toRead(c, me).can_send)
          return apiError(403, "chat_not_allowed", "Messages can no longer be sent here");
        const input = await body<{ body: string; attachment_file_id: number | null }>(request);
        if (!input.body?.trim() && !input.attachment_file_id)
          return apiError(422, "validation_error", "Write a message or attach a file");
        const message = {
          id: newId(),
          conversation_id: c.id,
          sender_id: me.id,
          sender: person(me.id),
          is_mine: true,
          body: input.body.trim(),
          attachment: null,
          created_at: isoNow(),
        };
        state().messages.push(message);
        c.read[me.id] = message.id;
        const { sender_id: _s, ...rest } = message;
        return json(rest, 201);
      }),
    ),
    http.post(
      `${B}/conversations/:id/read`,
      handler(portal, ({ me, params }) => {
        const c = member(me, Number(params.id));
        if (!c) return apiError(404, "not_found", "Conversation not found");
        const last = state()
          .messages.filter((m) => m.conversation_id === c.id)
          .at(-1);
        if (last) c.read[me.id] = last.id;
        return json({
          conversation_id: c.id,
          last_read_message_id: last?.id ?? null,
          unread_count: 0,
        });
      }),
    ),
    http.get(
      `${B}/unread-count`,
      handler(portal, ({ me }) => {
        const counts = state()
          .conversations.filter((c) => c.members.includes(me.id))
          .map((c) => toRead(c, me).unread_count);
        return json({
          total: counts.reduce((a, b) => a + b, 0),
          conversations: counts.filter(Boolean).length,
        });
      }),
    ),
    http.get(
      `${B}/updates`,
      handler(portal, ({ me, url }) => {
        const since = Number(url.searchParams.get("since") ?? 0);
        const mine = state().conversations.filter((c) => c.members.includes(me.id));
        const ids = new Set(mine.map((c) => c.id));
        const newer = state().messages.filter((m) => ids.has(m.conversation_id) && m.id > since);
        const cursor = Math.max(
          since,
          ...state()
            .messages.filter((m) => ids.has(m.conversation_id))
            .map((m) => m.id),
          0,
        );
        const changed = mine.filter((c) => newer.some((m) => m.conversation_id === c.id));
        const reads = mine.map((c) => toRead(c, me));
        return json({
          cursor,
          conversations: changed.map((c) => toRead(c, me)),
          unread_total: reads.reduce((a, r) => a + r.unread_count, 0),
          poll_interval_seconds: 5,
          poll_max_interval_seconds: 30,
        });
      }),
    ),
    http.post(
      `${B}/attachments`,
      handler(portal, () =>
        json(
          {
            file_id: newId(),
            original_name: "attachment.pdf",
            content_type: "application/pdf",
            size_bytes: 1024,
            url: null,
          },
          201,
        ),
      ),
    ),
  ];
}

export const chatHandlers = [
  ...routes("/chat", false),
  ...routes("/portal/chat", true),
  http.put(
    `${API}/chat/settings`,
    handler(false, async ({ request, me }) => {
      const perms = toMe(me);
      if (!perms.role?.is_superadmin && !perms.permissions.includes("general_setting:edit"))
        return apiError(403, "permission_denied", "You do not have permission");
      Object.assign(state().settings, await body(request));
      return json(state().settings);
    }),
  ),
  http.post(
    `${API}/chat/groups`,
    handler(false, async ({ request, me }) => {
      const input = await body<{ title: string; user_ids: number[] }>(request);
      const conversation: Conversation = {
        id: newId(),
        kind: "group",
        title: input.title,
        members: [me.id, ...input.user_ids.filter((id) => id !== me.id)],
        created_at: isoNow(),
        read: {},
      };
      state().conversations.unshift(conversation);
      return json(toRead(conversation, me), 201);
    }),
  ),
];
