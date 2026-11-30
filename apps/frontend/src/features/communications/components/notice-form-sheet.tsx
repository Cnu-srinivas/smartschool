"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Paperclip, Upload, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormSheet,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Label } from "@/components/ui/label";
import { MAX_UPLOAD_BYTES } from "@/features/files/schemas";
import { toIsoDate } from "@/lib/format";

import { noticesApi, useCreateNotice, useRoleOptions, useUpdateNotice } from "../api";
import { noticeFormSchema, type Notice, type NoticeFormValues } from "../schemas";
import { RichTextField } from "./rich-text-editor";

interface Attachment {
  file_id: number;
  name: string;
}

function emptyValues(): NoticeFormValues {
  return {
    title: "",
    body_html: "",
    audience_all_staff: true,
    audience_role_ids: [],
    audience_students: false,
    audience_parents: false,
    publish_date: toIsoDate(new Date()),
    expiry_date: null,
    send_notification: false,
  };
}

function toForm(n: Notice): NoticeFormValues {
  return {
    title: n.title,
    body_html: n.body_html,
    audience_all_staff: n.audience_all_staff,
    audience_role_ids: n.audience_role_ids,
    audience_students: n.audience_students,
    audience_parents: n.audience_parents,
    publish_date: n.publish_date,
    expiry_date: n.expiry_date,
    send_notification: n.send_notification,
  };
}

export function NoticeFormSheet({
  open,
  onOpenChange,
  notice,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  notice: Notice | null;
}) {
  const t = useTranslations("communications");
  const create = useCreateNotice();
  const update = useUpdateNotice();
  const roles = useRoleOptions();
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadId = useId();
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const form = useForm<NoticeFormValues>({
    resolver: zodResolver(noticeFormSchema),
    defaultValues: emptyValues(),
  });

  useEffect(() => {
    if (!open) return;
    form.reset(notice ? toForm(notice) : emptyValues());
    setAttachments(notice?.attachments.map((a) => ({ file_id: a.file_id, name: a.name })) ?? []);
  }, [open, notice, form]);

  const upload = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    if (file.size > MAX_UPLOAD_BYTES) {
      toast.error(t("file_too_large"));
      return;
    }
    setUploading(true);
    try {
      const meta = await noticesApi.upload(file);
      setAttachments((list) => [...list, { file_id: meta.id, name: meta.original_name }]);
    } catch {
      toast.error(t("upload_failed"));
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const onSubmit = (values: NoticeFormValues) => {
    const body = { ...values, attachment_file_ids: attachments.map((a) => a.file_id) };
    const handlers = {
      onSuccess: () => {
        toast.success(notice ? t("notice_updated") : t("notice_created"));
        onOpenChange(false);
      },
      onError: (error: unknown) =>
        applyServerErrors(error, form.setError, [
          "title",
          "body_html",
          "publish_date",
          "expiry_date",
          "audience_all_staff",
        ]),
    };
    if (notice) update.mutate({ id: notice.id, body }, handlers);
    else create.mutate(body, handlers);
  };

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={notice ? t("edit_notice") : t("new_notice")}
      form={form}
      onSubmit={onSubmit}
      pending={create.isPending || update.isPending || uploading}
      className="sm:max-w-2xl"
    >
      <TextField control={form.control} name="title" label={t("notice_title")} required />
      <RichTextField control={form.control} name="body_html" label={t("notice_body")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="publish_date" label={t("publish_date")} required />
        <DateField control={form.control} name="expiry_date" label={t("expiry_date")} />
      </div>
      <FormField
        control={form.control}
        name="audience_all_staff"
        render={() => (
          <FormItem>
            <FormLabel>{t("audience")}</FormLabel>
            <div className="grid gap-2">
              {(["audience_all_staff", "audience_students", "audience_parents"] as const).map(
                (name) => (
                  <FormField
                    key={name}
                    control={form.control}
                    name={name}
                    render={({ field }) => (
                      <div className="flex items-center gap-2">
                        <Checkbox
                          id={`notice-${name}`}
                          checked={field.value}
                          onCheckedChange={(v) => field.onChange(v === true)}
                        />
                        <Label htmlFor={`notice-${name}`} className="font-normal">
                          {t(name)}
                        </Label>
                      </div>
                    )}
                  />
                ),
              )}
            </div>
            <FormMessage />
          </FormItem>
        )}
      />
      <FormField
        control={form.control}
        name="audience_role_ids"
        render={({ field }) => (
          <FormItem>
            <FormLabel>{t("audience_roles")}</FormLabel>
            <div className="grid gap-2 sm:grid-cols-2">
              {(roles.data ?? []).map((role) => (
                <div key={role.id} className="flex items-center gap-2">
                  <Checkbox
                    id={`notice-role-${role.id}`}
                    checked={field.value.includes(role.id)}
                    onCheckedChange={(v) =>
                      field.onChange(
                        v === true
                          ? [...field.value.filter((id) => id !== role.id), role.id]
                          : field.value.filter((id) => id !== role.id),
                      )
                    }
                  />
                  <Label htmlFor={`notice-role-${role.id}`} className="font-normal">
                    {role.name}
                  </Label>
                </div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{t("audience_roles_hint")}</p>
          </FormItem>
        )}
      />
      <SwitchField
        control={form.control}
        name="send_notification"
        label={t("send_notification")}
        description={t("send_notification_hint")}
      />
      <div className="space-y-2">
        <Label htmlFor={uploadId}>{t("attachments")}</Label>
        <ul className="grid gap-1">
          {attachments.map((a) => (
            <li key={a.file_id} className="flex items-center gap-2 text-sm">
              <Paperclip className="size-3.5" aria-hidden />
              <span className="truncate">{a.name}</span>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-7"
                onClick={() =>
                  setAttachments((list) => list.filter((x) => x.file_id !== a.file_id))
                }
                aria-label={t("remove_attachment", { name: a.name })}
              >
                <X aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
        <input
          ref={fileInput}
          id={uploadId}
          type="file"
          className="sr-only"
          onChange={(e) => void upload(e.target.files)}
        />
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={uploading || attachments.length >= 10}
          onClick={() => fileInput.current?.click()}
        >
          {uploading ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
          {t("add_attachment")}
        </Button>
      </div>
    </EntityFormSheet>
  );
}
