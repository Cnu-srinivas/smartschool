"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { chatApi, chatKeys, type ChatBase } from "./api";
import type { ChatMessage, ChatUpdates } from "./schemas";
import { lastMessageId, mergeMessages, nextPollDelay } from "./utils";

const DEFAULT_BASE_SECONDS = 5;
const DEFAULT_MAX_SECONDS = 30;

/**
 * Short polling of `GET {base}/updates?since=<cursor>` (see docs: no websockets/SSE).
 * Starts at the server's advised interval (5 s), backs off ×1.5 while idle up to 30 s,
 * resets on activity and slows to the maximum while the tab is hidden.
 */
export function useChatPolling(
  base: ChatBase,
  onUpdates: (updates: ChatUpdates) => void,
  enabled = true,
) {
  const qc = useQueryClient();
  const cursor = useRef<number | null>(null);
  const delay = useRef(DEFAULT_BASE_SECONDS);
  const handler = useRef(onUpdates);
  useEffect(() => {
    handler.current = onUpdates;
  }, [onUpdates]);

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      let base_ = DEFAULT_BASE_SECONDS;
      let max = DEFAULT_MAX_SECONDS;
      let activity = false;
      try {
        const updates = await chatApi(base).updates(cursor.current ?? 0);
        base_ = updates.poll_interval_seconds || DEFAULT_BASE_SECONDS;
        max = updates.poll_max_interval_seconds || DEFAULT_MAX_SECONDS;
        const first = cursor.current === null;
        activity = !first && updates.conversations.length > 0;
        cursor.current = updates.cursor;
        qc.setQueryData(
          chatKeys.unread(base),
          (old: { total: number; conversations: number } | undefined) => ({
            total: updates.unread_total,
            conversations: old?.conversations ?? 0,
          }),
        );
        if (activity) {
          void qc.invalidateQueries({ queryKey: chatKeys.conversations(base) });
          handler.current(updates);
        }
      } catch {
        // Network or auth hiccup: keep polling with back-off.
      }
      if (stopped) return;
      delay.current = nextPollDelay({
        current: delay.current,
        base: base_,
        max,
        hadActivity: activity,
        hidden: typeof document !== "undefined" && document.visibilityState === "hidden",
      });
      timer = setTimeout(() => void poll(), delay.current * 1000);
    };
    void poll();
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        delay.current = DEFAULT_BASE_SECONDS;
        clearTimeout(timer);
        void poll();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [base, enabled, qc]);

  /** Call after the user's own activity (sending) so the next poll comes soon. */
  return useCallback(() => {
    delay.current = DEFAULT_BASE_SECONDS;
  }, []);
}

const PAGE = 50;

export interface ThreadState {
  messages: ChatMessage[];
  loading: boolean;
  error: unknown;
  hasOlder: boolean;
  loadingOlder: boolean;
  loadOlder: () => void;
  loadNewer: () => Promise<void>;
  append: (message: ChatMessage) => void;
  retry: () => void;
}

/** Messages of one conversation: the latest page, then incremental `after_id` fetches. */
export function useThread(base: ChatBase, conversationId: number | null): ThreadState {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [hasOlder, setHasOlder] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [reload, setReload] = useState(0);
  const messagesRef = useRef<ChatMessage[]>([]);
  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    if (conversationId === null) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setMessages([]);
    chatApi(base)
      .messages(conversationId, { limit: PAGE })
      .then((page) => {
        if (cancelled) return;
        setMessages(page.items);
        setHasOlder(page.total > page.items.length);
      })
      .catch((e: unknown) => !cancelled && setError(e))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [base, conversationId, reload]);

  const loadNewer = useCallback(async () => {
    if (conversationId === null) return;
    const after = lastMessageId(messagesRef.current) ?? 0;
    const page = await chatApi(base).messages(conversationId, { after_id: after, limit: 100 });
    if (page.items.length > 0) setMessages((current) => mergeMessages(current, page.items));
  }, [base, conversationId]);

  const loadOlder = useCallback(() => {
    if (conversationId === null || messagesRef.current.length === 0) return;
    const first = messagesRef.current[0];
    if (!first) return;
    setLoadingOlder(true);
    chatApi(base)
      .messages(conversationId, { before_id: first.id, limit: PAGE })
      .then((page) => {
        setMessages((current) => mergeMessages(page.items, current));
        setHasOlder(page.items.length === PAGE);
      })
      .catch(() => undefined)
      .finally(() => setLoadingOlder(false));
  }, [base, conversationId]);

  const append = useCallback((message: ChatMessage) => {
    setMessages((current) => mergeMessages(current, [message]));
  }, []);

  return {
    messages,
    loading,
    error,
    hasOlder,
    loadingOlder,
    loadOlder,
    loadNewer,
    append,
    retry: () => setReload((n) => n + 1),
  };
}
