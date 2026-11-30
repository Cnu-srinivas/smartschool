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
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import type { StaffOption } from "@/features/academics/schemas";
import { RichTextField } from "@/features/communications/components/rich-text-editor";

import { homeworkApi, useHomeworkMutation, useHomeworkSubjects } from "../api";
import {
  homeworkFormSchema,
  toHomeworkBody,
  type Homework,
  type HomeworkFile,
  type HomeworkFormValues,
} from "../schemas";
import { AttachmentsInput, subjectOptions, useClassSectionOptions } from "./shared";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyValues(): HomeworkFormValues {
  return {
    class_section_id: 0,
    subject_id: 0,
    staff_id: null,
    title: "",
    description: "",
    assign_date: today(),
    due_date: "",
    max_marks: "",
    allow_resubmission: true,
    allow_late_submission: false,
  };
}

function toForm(hw: Homework): HomeworkFormValues {
  return {
    class_section_id: hw.class_section.id,
    subject_id: hw.subject.id,
    staff_id: hw.staff?.id ?? null,
    title: hw.title,
    description: hw.description,
    assign_date: hw.assign_date,
    due_date: hw.due_date,
    max_marks: hw.max_marks ?? "",
    allow_resubmission: hw.allow_resubmission,
    allow_late_submission: hw.allow_late_submission,
  };
}

const FIELDS = [
  "class_section_id",
  "subject_id",
  "staff_id",
  "title",
  "description",
  "assign_date",
  "due_date",
  "max_marks",
] as const;

/** Create / edit homework (class-section, subject, dates, marks, rich text, attachments). */
export function HomeworkFormSheet({
  open,
  homework,
  onOpenChange,
}: {
  open: boolean;
  homework: Homework | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("homework");
  const form = useForm<HomeworkFormValues>({
    resolver: zodResolver(homeworkFormSchema),
    defaultValues: emptyValues(),
  });
  const [files, setFiles] = useState<HomeworkFile[]>([]);
  const classSections = useClassSectionOptions();
  const csId = useWatch({ control: form.control, name: "class_section_id" });
  const subjects = useHomeworkSubjects(csId || null);
  const save = useHomeworkMutation(
    ({ id, body }: { id: number | null; body: ReturnType<typeof toHomeworkBody> }) =>
      id ? homeworkApi.update(id, body) : homeworkApi.create(body),
  );

  useEffect(() => {
    if (!open) return;
    form.reset(homework ? toForm(homework) : emptyValues());
    setFiles(homework?.attachments ?? []);
  }, [open, homework, form]);

  // A subject that the newly chosen class-section does not offer is cleared.
  const subjectId = useWatch({ control: form.control, name: "subject_id" });
  useEffect(() => {
    if (!subjects.data || !subjectId) return;
    if (!subjects.data.some((s) => s.id === subjectId)) form.setValue("subject_id", 0);
  }, [subjects.data, subjectId, form]);

  const onSubmit = (values: HomeworkFormValues) =>
    save.mutate(
      {
        id: homework?.id ?? null,
        body: toHomeworkBody(
          values,
          files.map((f) => f.file_id),
        ),
      },
      {
        onSuccess: () => {
          toast.success(homework ? t("saved") : t("created"));
          onOpenChange(false);
        },
        onError: (error) => {
          applyServerErrors(error, form.setError, FIELDS);
        },
      },
    );

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={homework ? t("edit_title") : t("create_title")}
      description={t("form_description")}
      form={form}
      onSubmit={onSubmit}
      pending={save.isPending}
      className="sm:max-w-2xl"
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="class_section_id"
          label={t("class_section")}
          options={classSections}
          numeric
          required
        />
        <SelectField
          control={form.control}
          name="subject_id"
          label={t("subject")}
          options={subjectOptions(subjects.data)}
          placeholder={csId ? t("choose_subject") : t("choose_class_first")}
          disabled={!csId}
          numeric
          required
        />
      </div>
      <AsyncSelectField<HomeworkFormValues, "staff_id", StaffOption>
        control={form.control}
        name="staff_id"
        label={t("teacher")}
        description={t("teacher_hint")}
        endpoint="/homework/staff-options"
        toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
        initialOption={
          homework?.staff ? { value: homework.staff.id, label: homework.staff.name } : null
        }
      />
      <TextField control={form.control} name="title" label={t("title")} required />
      <RichTextField control={form.control} name="description" label={t("description")} required />
      <div className="grid gap-4 sm:grid-cols-3">
        <DateField control={form.control} name="assign_date" label={t("assign_date")} required />
        <DateField control={form.control} name="due_date" label={t("due_date")} required />
        <TextField
          control={form.control}
          name="max_marks"
          label={t("max_marks")}
          description={t("max_marks_hint")}
          inputMode="decimal"
          dir="ltr"
        />
      </div>
      <SwitchField
        control={form.control}
        name="allow_resubmission"
        label={t("allow_resubmission")}
        description={t("allow_resubmission_hint")}
      />
      <SwitchField
        control={form.control}
        name="allow_late_submission"
        label={t("allow_late_submission")}
        description={t("allow_late_submission_hint")}
      />
      <AttachmentsInput
        label={t("attachments")}
        value={files}
        onChange={setFiles}
        upload={homeworkApi.upload}
        disabled={save.isPending}
      />
    </EntityFormSheet>
  );
}
