"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { EntityFormDialog, TextField } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FormField, FormItem, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { useChatMutations, useChatSettings, useContacts, type ChatBase } from "../api";
import {
  groupFormSchema,
  type ChatPerson,
  type ChatSettings,
  type ChatUserKind,
  type GroupFormValues,
} from "../schemas";

function useAllowedKinds(base: ChatBase): ChatUserKind[] {
  const settings = useChatSettings(base);
  if (base === "/portal/chat") return ["staff"];
  const kinds: ChatUserKind[] = ["staff"];
  if (settings.data?.staff_student_enabled) kinds.push("student");
  if (settings.data?.staff_parent_enabled) kinds.push("parent");
  return kinds;
}

function ContactPicker({
  base,
  enabled,
  renderPerson,
}: {
  base: ChatBase;
  enabled: boolean;
  renderPerson: (person: ChatPerson) => ReactNode;
}) {
  const t = useTranslations("chat");
  const kinds = useAllowedKinds(base);
  const [kind, setKind] = useState<ChatUserKind>("staff");
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const contacts = useContacts(base, kind, q, enabled);

  return (
    <div className="grid gap-3">
      {kinds.length > 1 ? (
        <Tabs value={kind} onValueChange={(v) => setKind(v as ChatUserKind)}>
          <TabsList>
            {kinds.map((k) => (
              <TabsTrigger key={k} value={k}>
                {t(`kinds.${k}`)}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      ) : null}
      <Input
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder={t("search_people")}
        aria-label={t("search_people")}
      />
      <div className="max-h-72 overflow-y-auto rounded-md border">
        {contacts.isPending ? (
          <Skeleton className="h-32 w-full" />
        ) : contacts.isError ? (
          <ErrorState error={contacts.error} onRetry={() => void contacts.refetch()} />
        ) : contacts.data.items.length === 0 ? (
          <EmptyState title={t("no_people")} />
        ) : (
          <ul className="divide-y">
            {contacts.data.items.map((person) => (
              <li key={person.user_id}>{renderPerson(person)}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export function NewChatDialog({
  base,
  open,
  onClose,
  onOpened,
}: {
  base: ChatBase;
  open: boolean;
  onClose: () => void;
  onOpened: (conversationId: number) => void;
}) {
  const t = useTranslations("chat");
  const { openDirect } = useChatMutations(base);
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("new_chat")}</DialogTitle>
          <DialogDescription>{t("new_chat_hint")}</DialogDescription>
        </DialogHeader>
        <ContactPicker
          base={base}
          enabled={open}
          renderPerson={(person) => (
            <button
              type="button"
              disabled={openDirect.isPending}
              className="flex w-full flex-col items-start p-3 text-start hover:bg-muted"
              onClick={() =>
                openDirect.mutate(person.user_id, {
                  onSuccess: (conversation) => onOpened(conversation.id),
                })
              }
            >
              <span className="text-sm font-medium">{person.name}</span>
              {person.detail ? (
                <span className="text-xs text-muted-foreground">{person.detail}</span>
              ) : null}
            </button>
          )}
        />
      </DialogContent>
    </Dialog>
  );
}

export function NewGroupDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (conversationId: number) => void;
}) {
  const t = useTranslations("chat");
  const { createGroup } = useChatMutations("/chat");
  const form = useForm<GroupFormValues>({
    resolver: zodResolver(groupFormSchema),
    defaultValues: { title: "", user_ids: [] },
  });
  const [names, setNames] = useState<Record<number, string>>({});
  useEffect(() => {
    if (open) {
      form.reset({ title: "", user_ids: [] });
      setNames({});
    }
  }, [open, form]);
  const selected = useWatch({ control: form.control, name: "user_ids" });

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("new_group")}
      description={t("new_group_hint")}
      form={form}
      pending={createGroup.isPending}
      submitLabel={t("create_group")}
      onSubmit={(values) =>
        createGroup.mutate(values, {
          onSuccess: (conversation) => {
            toast.success(t("group_created"));
            onCreated(conversation.id);
          },
        })
      }
    >
      <TextField control={form.control} name="title" label={t("group_title")} required />
      <FormField
        control={form.control}
        name="user_ids"
        render={({ field }) => (
          <FormItem>
            <p className="text-sm font-medium">
              {t("members_selected", { count: field.value.length })}
            </p>
            {field.value.length > 0 ? (
              <p className="text-xs text-muted-foreground">
                {field.value.map((id) => names[id] ?? `#${id}`).join(", ")}
              </p>
            ) : null}
            <ContactPicker
              base="/chat"
              enabled={open}
              renderPerson={(person) => (
                <label className="flex cursor-pointer items-center gap-3 p-3 hover:bg-muted">
                  <Checkbox
                    checked={selected.includes(person.user_id)}
                    onCheckedChange={(checked) => {
                      setNames((n) => ({ ...n, [person.user_id]: person.name }));
                      field.onChange(
                        checked === true
                          ? [...field.value, person.user_id]
                          : field.value.filter((id) => id !== person.user_id),
                      );
                    }}
                  />
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{person.name}</span>
                    {person.detail ? (
                      <span className="block text-xs text-muted-foreground">{person.detail}</span>
                    ) : null}
                  </span>
                </label>
              )}
            />
            <FormMessage />
          </FormItem>
        )}
      />
    </EntityFormDialog>
  );
}

type SettingKey = "staff_student_enabled" | "staff_parent_enabled" | "portal_can_start";
const SETTING_KEYS: readonly SettingKey[] = [
  "staff_student_enabled",
  "staff_parent_enabled",
  "portal_can_start",
];

export function ChatSettingsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const t = useTranslations("chat");
  const tCommon = useTranslations("common");
  const settings = useChatSettings("/chat");
  const { updateSettings } = useChatMutations("/chat");
  const [draft, setDraft] = useState<Pick<ChatSettings, SettingKey> | null>(null);
  useEffect(() => {
    if (open && settings.data) {
      const { staff_student_enabled, staff_parent_enabled, portal_can_start } = settings.data;
      setDraft({ staff_student_enabled, staff_parent_enabled, portal_can_start });
    }
  }, [open, settings.data]);

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("settings")}</DialogTitle>
          <DialogDescription>{t("settings_hint")}</DialogDescription>
        </DialogHeader>
        {draft === null ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <div className="grid gap-3">
            {SETTING_KEYS.map((key) => (
              <label
                key={key}
                className="flex items-center justify-between gap-4 rounded-lg border p-3 text-sm"
              >
                <span>
                  <span className="block font-medium">{t(`setting.${key}`)}</span>
                  <span className="block text-xs text-muted-foreground">
                    {t(`setting.${key}_hint`)}
                  </span>
                </span>
                <Switch
                  checked={draft[key]}
                  onCheckedChange={(value) => setDraft({ ...draft, [key]: value })}
                />
              </label>
            ))}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            disabled={draft === null || updateSettings.isPending}
            onClick={() =>
              draft &&
              updateSettings.mutate(draft, {
                onSuccess: () => {
                  toast.success(t("settings_saved"));
                  onClose();
                },
              })
            }
          >
            {tCommon("save")}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
