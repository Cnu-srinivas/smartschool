"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormSheet,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";

import { alumniApi, useAlumniFilters, useAlumniMutation } from "../api";
import {
  EMPTY_EVENT,
  alumniEventFormSchema,
  eventFormToBody,
  eventToForm,
  type AlumniEvent,
  type AlumniEventFormValues,
} from "../schemas";

const ANY = "0";

export function AlumniEventSheet({
  event,
  open,
  onOpenChange,
}: {
  event: AlumniEvent | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("alumni");
  const filters = useAlumniFilters();
  const form = useForm<AlumniEventFormValues>({
    resolver: zodResolver(alumniEventFormSchema),
    defaultValues: EMPTY_EVENT,
  });
  useEffect(() => {
    if (open) form.reset(event ? eventToForm(event) : EMPTY_EVENT);
  }, [open, event, form]);
  const save = useAlumniMutation((body: Record<string, unknown>) =>
    event ? alumniApi.updateEvent(event.id, body) : alumniApi.createEvent(body),
  );

  const yearOptions = [
    { value: ANY, label: t("all_years") },
    ...(filters.data?.pass_out_years ?? []).map((y) => ({ value: String(y.id), label: y.name })),
  ];
  const classOptions = [
    { value: ANY, label: t("all_classes") },
    ...(filters.data?.classes ?? []).map((c) => ({ value: String(c.id), label: c.name })),
  ];

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={event ? t("edit_event") : t("add_event")}
      description={t("event_sheet_description")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(
          eventFormToBody({
            ...values,
            pass_out_year_id: values.pass_out_year_id || null,
            class_id: values.class_id || null,
          }),
          {
            onSuccess: () => {
              toast.success(event ? t("event_updated") : t("event_created"));
              onOpenChange(false);
            },
            onError: (error) => {
              applyServerErrors(error, form.setError, [
                "title",
                "event_date",
                "end_date",
                "venue",
                "description_html",
                "pass_out_year_id",
                "class_id",
              ]);
            },
          },
        )
      }
    >
      <TextField control={form.control} name="title" label={t("event_title")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="event_date" label={t("event_date")} required />
        <DateField control={form.control} name="end_date" label={t("end_date")} />
      </div>
      <TextField control={form.control} name="venue" label={t("venue")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="pass_out_year_id"
          label={t("audience_year")}
          options={yearOptions}
          numeric
        />
        <SelectField
          control={form.control}
          name="class_id"
          label={t("audience_class")}
          options={classOptions}
          numeric
        />
      </div>
      <p className="text-xs text-muted-foreground">{t("audience_hint")}</p>
      <TextareaField
        control={form.control}
        name="description_html"
        label={t("description")}
        description={t("description_hint")}
        rows={6}
      />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormSheet>
  );
}
