"use client";

import {
  ArrowLeft,
  Loader2,
  MessageSquarePlus,
  MessagesSquare,
  Paperclip,
  Send,
  Settings2,
  Users,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { isApiError } from "@/lib/api-client";
import { useMe } from "@/lib/auth/auth-provider";
import { Can } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { FeatureDisabled, usePortalFeature } from "@/features/portal/components/portal-section";

import { useChatMutations, useChatSettings, useConversations, type ChatBase } from "../api";
import { useChatPolling, useThread } from "../hooks";
import { MAX_MESSAGE, type ChatConversation, type ChatFile, type ChatMessage } from "../schemas";
import { filterConversations, initials, lastMessageId } from "../utils";
import { ChatSettingsDialog, NewChatDialog, NewGroupDialog } from "./chat-dialogs";

/** Staff chat (`/admin/chat`). */
export function AdminChatPage() {
  return (
    <RequirePermission perm="chat:view">
      <ChatWorkspace base="/chat" />
    </RequirePermission>
  );
}

/** Student / parent chat (`/portal/chat`), gated by the `chat` module + portal feature. */
export function PortalChatPage() {
  const t = useTranslations("chat");
  const enabled = usePortalFeature("chat", "chat");
  if (enabled === undefined) return <Skeleton className="h-96 w-full" />;
  if (!enabled) return <FeatureDisabled title={t("title")} />;
  return <ChatWorkspace base="/portal/chat" />;
}

export function ChatWorkspace({ base }: { base: ChatBase }) {
  const t = useTranslations("chat");
  const staff = base === "/chat";
  const conversations = useConversations(base);
  const settings = useChatSettings(base);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState<"direct" | "group" | "settings" | null>(null);
  const [incoming, setIncoming] = useState(0);

  const activeIdRef = useRef(activeId);
  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);
  const onUpdates = useCallback((updates: { conversations: ChatConversation[] }) => {
    if (updates.conversations.some((c) => c.id === activeIdRef.current)) setIncoming((n) => n + 1);
  }, []);
  const poke = useChatPolling(base, onUpdates);

  const items = useMemo(
    () => filterConversations(conversations.data?.items ?? [], search),
    [conversations.data, search],
  );
  const active = conversations.data?.items.find((c) => c.id === activeId) ?? null;
  const canStart = staff || settings.data?.portal_can_start !== false;

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <>
            {staff ? (
              <Can perm="general_setting:edit">
                <Button variant="outline" onClick={() => setDialog("settings")}>
                  <Settings2 data-icon="inline-start" aria-hidden />
                  {t("settings")}
                </Button>
              </Can>
            ) : null}
            {staff ? (
              <Button variant="outline" onClick={() => setDialog("group")}>
                <Users data-icon="inline-start" aria-hidden />
                {t("new_group")}
              </Button>
            ) : null}
            {canStart ? (
              <Button onClick={() => setDialog("direct")}>
                <MessageSquarePlus data-icon="inline-start" aria-hidden />
                {t("new_chat")}
              </Button>
            ) : null}
          </>
        }
      />
      <div className="grid min-h-[60vh] gap-4 md:grid-cols-[18rem_1fr]">
        <aside
          className={cn("flex flex-col gap-2 rounded-lg border p-2", active && "hidden md:flex")}
          aria-label={t("conversations")}
        >
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("search")}
            aria-label={t("search")}
          />
          {conversations.isPending ? (
            <div className="space-y-2" role="status" aria-label={t("loading")}>
              {Array.from({ length: 5 }, (_, i) => (
                <Skeleton key={i} className="h-14 w-full" />
              ))}
            </div>
          ) : conversations.isError ? (
            <ErrorState error={conversations.error} onRetry={() => void conversations.refetch()} />
          ) : items.length === 0 ? (
            <EmptyState
              icon={MessagesSquare}
              title={t("no_conversations")}
              description={canStart ? t("no_conversations_hint") : t("no_conversations_wait")}
            />
          ) : (
            <ul className="flex flex-col gap-1 overflow-y-auto">
              {items.map((c) => (
                <li key={c.id}>
                  <ConversationButton
                    conversation={c}
                    active={c.id === activeId}
                    onSelect={() => setActiveId(c.id)}
                  />
                </li>
              ))}
            </ul>
          )}
        </aside>
        <section
          className={cn(
            "flex min-h-[60vh] flex-col rounded-lg border",
            !active && "hidden md:flex",
          )}
          aria-label={active ? active.title : t("thread")}
        >
          {active ? (
            <Thread
              key={active.id}
              base={base}
              conversation={active}
              incoming={incoming}
              onBack={() => setActiveId(null)}
              onSent={poke}
            />
          ) : (
            <div className="flex flex-1 items-center justify-center p-6">
              <EmptyState icon={MessagesSquare} title={t("pick_conversation")} />
            </div>
          )}
        </section>
      </div>
      <NewChatDialog
        base={base}
        open={dialog === "direct"}
        onClose={() => setDialog(null)}
        onOpened={(id) => {
          setDialog(null);
          setActiveId(id);
        }}
      />
      {staff ? (
        <>
          <NewGroupDialog
            open={dialog === "group"}
            onClose={() => setDialog(null)}
            onCreated={(id) => {
              setDialog(null);
              setActiveId(id);
            }}
          />
          <ChatSettingsDialog open={dialog === "settings"} onClose={() => setDialog(null)} />
        </>
      ) : null}
    </div>
  );
}

function ConversationButton({
  conversation,
  active,
  onSelect,
}: {
  conversation: ChatConversation;
  active: boolean;
  onSelect: () => void;
}) {
  const t = useTranslations("chat");
  const last = conversation.last_message;
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={active ? "true" : undefined}
      className={cn(
        "flex w-full items-center gap-3 rounded-md p-2 text-start hover:bg-muted",
        active && "bg-muted",
      )}
    >
      <Avatar className="size-9">
        <AvatarFallback>
          {conversation.kind === "group" ? (
            <Users className="size-4" aria-hidden />
          ) : (
            initials(conversation.title)
          )}
        </AvatarFallback>
      </Avatar>
      <span className="min-w-0 flex-1">
        <span className="flex items-center justify-between gap-2">
          <span className="truncate text-sm font-medium">{conversation.title}</span>
          {conversation.last_message_at ? (
            <DateText
              value={conversation.last_message_at}
              className="shrink-0 text-xs text-muted-foreground"
            />
          ) : null}
        </span>
        <span className="flex items-center justify-between gap-2">
          <span className="truncate text-xs text-muted-foreground">
            {last
              ? `${last.is_mine ? `${t("you")}: ` : ""}${last.body || (last.attachment ? t("attachment") : "")}`
              : t("no_messages_yet")}
          </span>
          {conversation.unread_count > 0 ? (
            <Badge
              className="shrink-0"
              aria-label={t("unread_count", { count: conversation.unread_count })}
            >
              {conversation.unread_count}
            </Badge>
          ) : null}
        </span>
      </span>
    </button>
  );
}

function Thread({
  base,
  conversation,
  incoming,
  onBack,
  onSent,
}: {
  base: ChatBase;
  conversation: ChatConversation;
  incoming: number;
  onBack: () => void;
  onSent: () => void;
}) {
  const t = useTranslations("chat");
  const thread = useThread(base, conversation.id);
  const { markRead } = useChatMutations(base);
  const bottom = useRef<HTMLDivElement>(null);
  const lastId = lastMessageId(thread.messages);
  const { loadNewer } = thread;

  // New messages announced by the poll.
  useEffect(() => {
    if (incoming > 0) void loadNewer().catch(() => undefined);
  }, [incoming, loadNewer]);

  // Read receipt for what is on screen.
  const readUpTo = useRef<number | null>(null);
  useEffect(() => {
    if (lastId === null || readUpTo.current === lastId) return;
    readUpTo.current = lastId;
    markRead.mutate({ id: conversation.id, lastMessageId: lastId });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mutate is stable enough; avoid loops
  }, [lastId, conversation.id]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [lastId]);

  const me = useMe();
  const others = conversation.participants.filter((p) => p.user_id !== me.id);

  return (
    <>
      <header className="flex items-center gap-2 border-b p-3">
        <Button
          variant="ghost"
          size="icon"
          className="md:hidden"
          aria-label={t("back")}
          onClick={onBack}
        >
          <ArrowLeft className="rtl:rotate-180" aria-hidden />
        </Button>
        <div className="min-w-0">
          <h2 className="truncate font-semibold">{conversation.title}</h2>
          <p className="truncate text-xs text-muted-foreground">
            {others
              .map((p) =>
                p.detail
                  ? `${p.name} (${t(`kinds.${p.kind}`)} · ${p.detail})`
                  : `${p.name} (${t(`kinds.${p.kind}`)})`,
              )
              .join(", ")}
          </p>
        </div>
      </header>
      <div className="flex-1 space-y-2 overflow-y-auto p-3" aria-live="polite">
        {thread.loading ? (
          <div className="space-y-2" role="status" aria-label={t("loading")}>
            <Skeleton className="h-10 w-2/3" />
            <Skeleton className="ms-auto h-10 w-1/2" />
            <Skeleton className="h-10 w-3/5" />
          </div>
        ) : thread.error ? (
          <ErrorState error={thread.error} onRetry={thread.retry} />
        ) : thread.messages.length === 0 ? (
          <EmptyState title={t("no_messages_yet")} description={t("say_hello")} />
        ) : (
          <>
            {thread.hasOlder ? (
              <div className="flex justify-center">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={thread.loadingOlder}
                  onClick={thread.loadOlder}
                >
                  {thread.loadingOlder ? <Loader2 className="animate-spin" aria-hidden /> : null}
                  {t("load_older")}
                </Button>
              </div>
            ) : null}
            <ol className="space-y-2">
              {thread.messages.map((m) => (
                <MessageBubble key={m.id} message={m} showSender={conversation.kind === "group"} />
              ))}
            </ol>
          </>
        )}
        <div ref={bottom} />
      </div>
      {conversation.can_send ? (
        <Composer
          base={base}
          conversationId={conversation.id}
          onSent={(message) => {
            thread.append(message);
            readUpTo.current = message.id;
            onSent();
          }}
        />
      ) : (
        <p className="border-t p-3 text-sm text-muted-foreground">{t("read_only")}</p>
      )}
    </>
  );
}

function MessageBubble({ message, showSender }: { message: ChatMessage; showSender: boolean }) {
  const t = useTranslations("chat");
  return (
    <li className={cn("flex", message.is_mine ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[80%] space-y-1 rounded-lg px-3 py-2 text-sm",
          message.is_mine ? "bg-primary text-primary-foreground" : "bg-muted",
        )}
      >
        {showSender && !message.is_mine ? (
          <p className="text-xs font-medium opacity-80">{message.sender.name}</p>
        ) : null}
        {/* Plain text rendered by React (escaped); never HTML. */}
        {message.body ? <p className="break-words whitespace-pre-wrap">{message.body}</p> : null}
        {message.attachment ? (
          <a
            href={message.attachment.url ?? undefined}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 underline"
          >
            <Paperclip className="size-3.5" aria-hidden />
            {message.attachment.original_name}
          </a>
        ) : null}
        <p className="text-end text-[0.7rem] opacity-70">
          <DateText value={message.created_at} withTime />
          <span className="sr-only">
            {message.is_mine ? t("sent_by_you") : message.sender.name}
          </span>
        </p>
      </div>
    </li>
  );
}

const ATTACH_ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.gif,.doc,.docx,.xls,.xlsx,.txt";

function Composer({
  base,
  conversationId,
  onSent,
}: {
  base: ChatBase;
  conversationId: number;
  onSent: (message: ChatMessage) => void;
}) {
  const t = useTranslations("chat");
  const tErrors = useTranslations("errors");
  const { send, upload } = useChatMutations(base);
  const [body, setBody] = useState("");
  const [attachment, setAttachment] = useState<ChatFile | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const canSend = (body.trim() !== "" || attachment !== null) && body.length <= MAX_MESSAGE;

  const submit = () => {
    if (!canSend || send.isPending) return;
    send.mutate(
      { id: conversationId, body: body.trim(), attachment_file_id: attachment?.file_id ?? null },
      {
        onSuccess: (message) => {
          setBody("");
          setAttachment(null);
          onSent(message);
        },
      },
    );
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form
      className="space-y-2 border-t p-3"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      {attachment ? (
        <div className="flex items-center gap-2 text-sm">
          <Paperclip className="size-4" aria-hidden />
          <span className="truncate">{attachment.original_name}</span>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t("remove_attachment")}
            onClick={() => setAttachment(null)}
          >
            <X aria-hidden />
          </Button>
        </div>
      ) : null}
      <div className="flex items-end gap-2">
        <input
          ref={fileRef}
          type="file"
          accept={ATTACH_ACCEPT}
          className="sr-only"
          aria-label={t("attach")}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (!file) return;
            upload.mutate(file, {
              onSuccess: (stored) => setAttachment(stored),
              onError: (e) => toast.error(isApiError(e) ? e.message : tErrors("generic")),
              onSettled: () => {
                if (fileRef.current) fileRef.current.value = "";
              },
            });
          }}
        />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={t("attach")}
          disabled={upload.isPending}
          onClick={() => fileRef.current?.click()}
        >
          {upload.isPending ? (
            <Loader2 className="animate-spin" aria-hidden />
          ) : (
            <Paperclip aria-hidden />
          )}
        </Button>
        <Textarea
          rows={2}
          value={body}
          maxLength={MAX_MESSAGE}
          onChange={(e) => setBody(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={t("type_message")}
          aria-label={t("type_message")}
          className="min-h-10 flex-1 resize-none"
        />
        <Button
          type="submit"
          size="icon"
          aria-label={t("send")}
          disabled={!canSend || send.isPending}
        >
          {send.isPending ? (
            <Loader2 className="animate-spin" aria-hidden />
          ) : (
            <Send className="rtl:-scale-x-100" aria-hidden />
          )}
        </Button>
      </div>
    </form>
  );
}
