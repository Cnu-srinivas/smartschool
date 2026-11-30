"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import {
  AsyncSelectField,
  DateField,
  EntityFormSheet,
  SelectField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import type { StaffOption } from "@/features/academics/schemas";
import { RichTextField } from "@/features/communications/components/rich-text-editor";
import {
  AttachmentsInput,
  subjectOptions,
  useClassSectionOptions,
} from "@/features/homework/components/shared";

import {
  lessonPlanApi,
  useLessonPlanMutation,
  useLessonPlanSubjects,
  useLessons,
  usePeriods,
  useTopics,
  type EntryBody,
} from "../api";
import {
  entryFormSchema,
  type EntryFormValues,
  type LessonPlanEntry,
  type LessonPlanFile,
} from "../schemas";
import { shortTime } from "./shared";

function emptyValues(defaults: EntryDefaults): EntryFormValues {
  return {
    class_section_id: defaults.classSectionId ?? 0,
    subject_id: defaults.subjectId ?? 0,
    lesson_id: 0,
    topic_id: 0,
    plan_date: defaults.date ?? new Date().toISOString().slice(0, 10),
    timetable_entry_id: null,
    time_from: "",
    time_to: "",
    staff_id: null,
    sub_topic: "",
    teaching_method: "",
    general_objectives: "",
    previous_knowledge: "",
    comprehensive_questions: "",
    presentation: "",
    lecture_video_url: "",
  };
}

function toForm(e: LessonPlanEntry): EntryFormValues {
  return {
    class_section_id: e.class_section.id,
    subject_id: e.subject.id,
    lesson_id: e.lesson_id,
    topic_id: e.topic_id,
    plan_date: e.plan_date,
    timetable_entry_id: e.timetable_entry_id,
    time_from: shortTime(e.time_from),
    time_to: shortTime(e.time_to),
    staff_id: e.staff?.id ?? null,
    sub_topic: e.sub_topic ?? "",
    teaching_method: e.teaching_method ?? "",
    general_objectives: e.general_objectives ?? "",
    previous_knowledge: e.previous_knowledge ?? "",
    comprehensive_questions: e.comprehensive_questions ?? "",
    presentation: e.presentation ?? "",
    lecture_video_url: e.lecture_video_url ?? "",
  };
}

/** Form values -> API body (empty strings become null). */
export function toEntryBody(values: EntryFormValues, attachmentIds: number[]): EntryBody {
  const orNull = (v: string) => (v.trim() === "" ? null : v);
  const period = values.timetable_entry_id || null;
  return {
    topic_id: values.topic_id,
    plan_date: values.plan_date,
    timetable_entry_id: period,
    // A timetable period provides the times.
    time_from: period ? null : orNull(values.time_from),
    time_to: period ? null : orNull(values.time_to),
    staff_id: values.staff_id,
    sub_topic: orNull(values.sub_topic.trim()),
    teaching_method: orNull(values.teaching_method),
    general_objectives: orNull(values.general_objectives),
    previous_knowledge: orNull(values.previous_knowledge),
    comprehensive_questions: orNull(values.comprehensive_questions),
    presentation: orNull(values.presentation),
    lecture_video_url: orNull(values.lecture_video_url.trim()),
    attachment_file_ids: attachmentIds,
  };
}

export interface EntryDefaults {
  classSectionId?: number;
  subjectId?: number;
  date?: string;
}

const FIELDS = [
  "topic_id",
  "plan_date",
  "timetable_entry_id",
  "time_from",
  "time_to",
  "staff_id",
  "sub_topic",
  "lecture_video_url",
] as const;

export function EntryFormSheet({
  open,
  entry,
  defaults,
  onOpenChange,
}: {
  open: boolean;
  entry: LessonPlanEntry | null;
  defaults: EntryDefaults;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("lessonPlan");
  const form = useForm<EntryFormValues>({
    resolver: zodResolver(entryFormSchema),
    defaultValues: emptyValues(defaults),
  });
  const [files, setFiles] = useState<LessonPlanFile[]>([]);
  const classSections = useClassSectionOptions();
  const [csId, subjectId, lessonId, planDate, periodId] = useWatch({
    control: form.control,
    name: ["class_section_id", "subject_id", "lesson_id", "plan_date", "timetable_entry_id"],
  });
  const subjects = useLessonPlanSubjects(csId || null);
  const lessons = useLessons(
    { size: 200, class_section_id: csId, subject_id: subjectId },
    Boolean(csId && subjectId),
  );
  const topics = useTopics({ size: 200, lesson_id: lessonId }, Boolean(lessonId));
  const periods = usePeriods({ class_section_id: csId || undefined, date: planDate || undefined });
  const save = useLessonPlanMutation(({ id, body }: { id: number | null; body: EntryBody }) =>
    id ? lessonPlanApi.updateEntry(id, body) : lessonPlanApi.createEntry(body),
  );

  useEffect(() => {
    if (!open) return;
    form.reset(entry ? toForm(entry) : emptyValues(defaults));
    setFiles(entry?.attachments ?? []);
    // `defaults` is read only when the sheet opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, entry, form]);

  const periodOptions = (periods.data ?? [])
    .filter((p) => !subjectId || p.subject.id === subjectId)
    .map((p) => ({
      value: String(p.id),
      label: `${shortTime(p.start_time)}–${shortTime(p.end_time)} · ${p.subject.name}${
        p.staff ? ` · ${p.staff.name}` : ""
      }`,
    }));

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={entry ? t("edit_plan") : t("create_plan")}
      description={t("plan_form_description")}
      form={form}
      pending={save.isPending}
      className="sm:max-w-3xl"
      onSubmit={(values) =>
        save.mutate(
          {
            id: entry?.id ?? null,
            body: toEntryBody(
              values,
              files.map((f) => f.file_id),
            ),
          },
          {
            onSuccess: () => {
              toast.success(entry ? t("plan_saved") : t("plan_created"));
              onOpenChange(false);
            },
            onError: (error) => {
              applyServerErrors(error, form.setError, FIELDS);
            },
          },
        )
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="class_section_id"
          label={t("class_section")}
          options={classSections}
          disabled={entry !== null}
          numeric
          required
        />
        <SelectField
          control={form.control}
          name="subject_id"
          label={t("subject")}
          options={subjectOptions(subjects.data)}
          disabled={entry !== null || !csId}
          numeric
          required
        />
        <SelectField
          control={form.control}
          name="lesson_id"
          label={t("lesson")}
          options={(lessons.data?.items ?? []).map((l) => ({ value: String(l.id), label: l.name }))}
          disabled={!subjectId}
          numeric
          required
        />
        <SelectField
          control={form.control}
          name="topic_id"
          label={t("topic")}
          options={(topics.data?.items ?? []).map((tp) => ({
            value: String(tp.id),
            label: tp.name,
          }))}
          disabled={!lessonId}
          numeric
          required
        />
        <DateField control={form.control} name="plan_date" label={t("date")} required />
        <SelectField
          control={form.control}
          name="timetable_entry_id"
          label={t("period")}
          description={periodOptions.length === 0 ? t("no_periods") : t("period_hint")}
          options={[{ value: "0", label: t("no_period") }, ...periodOptions]}
          numeric
        />
        {!periodId ? (
          <>
            <TextField
              control={form.control}
              name="time_from"
              label={t("time_from")}
              type="time"
              dir="ltr"
              required
            />
            <TextField
              control={form.control}
              name="time_to"
              label={t("time_to")}
              type="time"
              dir="ltr"
              required
            />
          </>
        ) : null}
      </div>
      <AsyncSelectField<EntryFormValues, "staff_id", StaffOption>
        control={form.control}
        name="staff_id"
        label={t("teacher")}
        description={t("teacher_hint")}
        endpoint="/lesson-plan/staff-options"
        toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
        initialOption={entry?.staff ? { value: entry.staff.id, label: entry.staff.name } : null}
      />
      <TextField control={form.control} name="sub_topic" label={t("sub_topic")} />
      <RichTextField
        control={form.control}
        name="general_objectives"
        label={t("general_objectives")}
      />
      <RichTextField control={form.control} name="teaching_method" label={t("teaching_method")} />
      <RichTextField
        control={form.control}
        name="previous_knowledge"
        label={t("previous_knowledge")}
      />
      <RichTextField
        control={form.control}
        name="comprehensive_questions"
        label={t("comprehensive_questions")}
      />
      <RichTextField control={form.control} name="presentation" label={t("presentation")} />
      <TextField
        control={form.control}
        name="lecture_video_url"
        label={t("lecture_video_url")}
        description={t("video_url_hint")}
        dir="ltr"
        type="url"
      />
      <AttachmentsInput
        label={t("attachments")}
        value={files}
        onChange={setFiles}
        upload={lessonPlanApi.upload}
        disabled={save.isPending}
      />
    </EntityFormSheet>
  );
}
