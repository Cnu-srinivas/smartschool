"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { RotateCcw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { EntityFormSheet, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { usePermission } from "@/lib/permissions";

import {
  useCreateTemplate,
  useResetEventTemplate,
  useSaveEventTemplate,
  useUpdateTemplate,
} from "../api";
import {
  templateFormSchema,
  type Template,
  type TemplateChannel,
  type TemplateFormValues,
} from "../schemas";
import { TemplatePreview } from "./template-preview";

const GLOBAL_VARIABLES = ["recipient_name", "school_name"];

interface TemplateEditorProps {
  channel: TemplateChannel;
  /** An event template, an existing custom template, or null = new custom template. */
  template: Template | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function toForm(template: Template | null): TemplateFormValues {
  return {
    name: template?.name ?? "",
    subject: template?.subject ?? "",
    body: template?.body ?? "",
    provider_template_id: template?.provider_template_id ?? "",
  };
}

export function TemplateEditor({ channel, template, open, onOpenChange }: TemplateEditorProps) {
  const t = useTranslations("communications");
  const resource = channel === "email" ? "email_template" : "sms_template";
  const canEdit = usePermission(resource, "edit");
  const saveEvent = useSaveEventTemplate();
  const reset = useResetEventTemplate();
  const create = useCreateTemplate();
  const update = useUpdateTemplate();
  const form = useForm<TemplateFormValues>({
    resolver: zodResolver(templateFormSchema),
    defaultValues: toForm(template),
  });
  const isEvent = Boolean(template?.event_key);
  const variables = template?.variables.length ? template.variables : GLOBAL_VARIABLES;
  const [subject, body] = useWatch({ control: form.control, name: ["subject", "body"] });

  useEffect(() => {
    if (open) form.reset(toForm(template));
  }, [open, template, form]);

  const insert = (name: string) => {
    const current = form.getValues("body");
    form.setValue("body", `${current}{{ ${name} }}`, { shouldDirty: true });
  };

  const handlers = {
    onSuccess: () => {
      toast.success(t("template_saved"));
      onOpenChange(false);
    },
    onError: (error: unknown) =>
      applyServerErrors(error, form.setError, ["name", "subject", "body", "provider_template_id"]),
  };

  const onSubmit = (values: TemplateFormValues) => {
    const payload = {
      subject: channel === "email" ? values.subject : null,
      body: values.body,
      provider_template_id: values.provider_template_id || null,
    };
    if (template?.event_key) {
      saveEvent.mutate({ key: template.event_key, channel, body: payload }, handlers);
    } else if (template?.id) {
      update.mutate({ id: template.id, body: { ...payload, name: values.name } }, handlers);
    } else {
      if (values.name.trim().length < 2) {
        form.setError("name", { message: "min_2" });
        return;
      }
      create.mutate({ ...payload, channel, name: values.name }, handlers);
    }
  };

  const title = template
    ? t("edit_template", { name: template.event_label ?? template.name })
    : t("new_template");

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={isEvent ? template?.event_key : undefined}
      form={form}
      onSubmit={onSubmit}
      pending={saveEvent.isPending || create.isPending || update.isPending}
      className="sm:max-w-3xl"
    >
      {!isEvent ? (
        <TextField control={form.control} name="name" label={t("template_name")} required />
      ) : null}
      {channel === "email" ? (
        <TextField control={form.control} name="subject" label={t("subject")} required />
      ) : null}
      <TextareaField
        control={form.control}
        name="body"
        label={channel === "email" ? t("body_html") : t("sms_text")}
        description={channel === "email" ? t("body_html_hint") : undefined}
        rows={channel === "email" ? 10 : 5}
        required
      />
      <div className="space-y-1">
        <p className="text-sm font-medium">{t("variables")}</p>
        <div className="flex flex-wrap gap-1" role="list" aria-label={t("variables")}>
          {variables.map((name) => (
            <Badge key={name} variant="outline" role="listitem" className="font-mono">
              <button
                type="button"
                onClick={() => insert(name)}
                disabled={!canEdit}
                aria-label={t("insert_variable", { name })}
              >
                {`{{ ${name} }}`}
              </button>
            </Badge>
          ))}
        </div>
      </div>
      {channel === "sms" ? (
        <TextField
          control={form.control}
          name="provider_template_id"
          label={t("provider_template_id")}
          description={t("provider_template_id_hint")}
        />
      ) : null}
      <div className="space-y-2">
        <p className="text-sm font-medium">{t("preview")}</p>
        <TemplatePreview
          channel={channel}
          eventKey={template?.event_key ?? null}
          subject={subject}
          body={body}
        />
      </div>
      {isEvent && template && !template.is_default && canEdit ? (
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={reset.isPending}
            onClick={() =>
              reset.mutate(
                { key: template.event_key ?? "", channel },
                {
                  onSuccess: () => {
                    toast.success(t("template_reset"));
                    onOpenChange(false);
                  },
                },
              )
            }
          >
            <RotateCcw aria-hidden />
            {t("reset_default")}
          </Button>
        </div>
      ) : null}
    </EntityFormSheet>
  );
}
