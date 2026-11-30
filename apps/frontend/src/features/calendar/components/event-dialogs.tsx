"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, type ReactNode } from "react";
import { useForm, useWatch } from "react-hook-form";

import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormSheet,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

import {
  EVENT_AUDIENCES,
  eventFormSchema,
  type CalendarEvent,
  type EventAudience,
  type EventFormValues,
  type FeedItem,
} from "../schemas";
import { shortTime } from "../utils";
import { ClassSectionsField, ColorField, RolesField } from "./fields";

const EVENT_FIELDS = [
  "title",
  "description",
  "start_date",
  "end_date",
  "start_time",
  "end_time",
  "color",
  "audience",
  "role_ids",
  "class_section_ids",
] as const;

export function emptyEvent(day: string): EventFormValues {
  return {
    title: "",
    description: "",
    start_date: day,
    end_date: null,
    all_day: true,
    start_time: "",
    end_time: "",
    color: "#2563eb",
    audience: "private",
    role_ids: [],
    class_section_ids: [],
  };
}

export function eventToForm(e: CalendarEvent): EventFormValues {
  return {
    title: e.title,
    description: e.description ?? "",
    start_date: e.start_date,
    end_date: e.end_date === e.start_date ? null : e.end_date,
    all_day: e.start_time === null,
    start_time: shortTime(e.start_time),
    end_time: shortTime(e.end_time),
    color: e.color,
    audience: e.audience,
    role_ids: e.roles.map((r) => r.id),
    class_section_ids: e.class_sections.map((c) => c.id),
  };
}

/** Create / edit a calendar event with its audience. */
export function EventFormSheet({
  open,
  event,
  defaultDay,
  pending,
  onOpenChange,
  onSubmit,
}: {
  open: boolean;
  event: CalendarEvent | null;
  defaultDay: string;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (values: EventFormValues, setError: (error: unknown) => void) => void;
}) {
  const t = useTranslations("calendar");
  const form = useForm<EventFormValues>({
    resolver: zodResolver(eventFormSchema),
    defaultValues: emptyEvent(defaultDay),
  });
  const allDay = useWatch({ control: form.control, name: "all_day" });
  const audience = useWatch({ control: form.control, name: "audience" });
  useEffect(() => {
    if (open) form.reset(event ? eventToForm(event) : emptyEvent(defaultDay));
  }, [open, event, defaultDay, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={event ? t("events.edit") : t("events.add")}
      form={form}
      pending={pending}
      onSubmit={(values) =>
        onSubmit(values, (error) => applyServerErrors(error, form.setError, EVENT_FIELDS))
      }
    >
      <TextField control={form.control} name="title" label={t("events.title_field")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField
          control={form.control}
          name="start_date"
          label={t("events.start_date")}
          required
        />
        <DateField
          control={form.control}
          name="end_date"
          label={t("events.end_date")}
          description={t("events.end_date_hint")}
        />
      </div>
      <SwitchField control={form.control} name="all_day" label={t("events.all_day")} />
      {!allDay ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            control={form.control}
            name="start_time"
            label={t("events.start_time")}
            type="time"
            dir="ltr"
            required
          />
          <TextField
            control={form.control}
            name="end_time"
            label={t("events.end_time")}
            type="time"
            dir="ltr"
            required
          />
        </div>
      ) : null}
      <SelectField
        control={form.control}
        name="audience"
        label={t("events.audience")}
        description={t(`audience_hints.${audience}`)}
        options={EVENT_AUDIENCES.map((a) => ({ value: a, label: t(`audiences.${a}`) }))}
      />
      {audience === "roles" ? (
        <RolesField control={form.control} name="role_ids" label={t("events.roles")} required />
      ) : null}
      {audience === "class_sections" ? (
        <ClassSectionsField
          control={form.control}
          name="class_section_ids"
          label={t("class_sections")}
          required
        />
      ) : null}
      <ColorField control={form.control} name="color" label={t("color")} />
      <TextareaField control={form.control} name="description" label={t("description")} rows={4} />
    </EntityFormSheet>
  );
}

/** Read-only details of a calendar item (holiday, someone else's event, to-do). */
export function ItemDetailsDialog({
  item,
  onOpenChange,
  actions,
}: {
  item: FeedItem | null;
  onOpenChange: (open: boolean) => void;
  actions?: ReactNode;
}) {
  const t = useTranslations("calendar");
  return (
    <Dialog open={item !== null} onOpenChange={onOpenChange}>
      <DialogContent>
        {item ? (
          <>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <span
                  className="inline-block size-3 rounded-full"
                  style={{ backgroundColor: item.color }}
                  aria-hidden
                />
                {item.title}
              </DialogTitle>
              <DialogDescription>
                {item.kind === "holiday"
                  ? `${item.holiday_type ?? t("kinds.holiday")}${
                      item.counts_as_holiday ? ` · ${t("holiday_types.day_off")}` : ""
                    }`
                  : item.kind === "event"
                    ? t(`audiences.${(item.audience ?? "private") as EventAudience}`)
                    : t("kinds.todo")}
              </DialogDescription>
            </DialogHeader>
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-xs text-muted-foreground">{t("events.start_date")}</dt>
                <dd>
                  <DateText value={item.start_date} />
                  {item.start_time ? <span dir="ltr"> {shortTime(item.start_time)}</span> : null}
                </dd>
              </div>
              {item.end_date !== item.start_date || item.end_time ? (
                <div>
                  <dt className="text-xs text-muted-foreground">{t("events.end_date")}</dt>
                  <dd>
                    <DateText value={item.end_date} />
                    {item.end_time ? <span dir="ltr"> {shortTime(item.end_time)}</span> : null}
                  </dd>
                </div>
              ) : null}
              {item.description ? (
                <div className="sm:col-span-2">
                  <dt className="text-xs text-muted-foreground">{t("description")}</dt>
                  <dd className="break-words whitespace-pre-wrap">{item.description}</dd>
                </div>
              ) : null}
            </dl>
            <DialogFooter>
              {actions}
              <Button variant="outline" onClick={() => onOpenChange(false)}>
                {t("close")}
              </Button>
            </DialogFooter>
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
