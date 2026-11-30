"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import {
  EntityFormSheet,
  NumberField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";

import { RichTextField } from "@/features/communications/components/rich-text-editor";

import { useExamMutations } from "../api";
import {
  examFormSchema,
  toExamInput,
  toLocalInput,
  windowMinutes,
  type ExamFormValues,
  type OnlineExam,
} from "../schemas";

function defaults(): ExamFormValues {
  const start = new Date();
  start.setMinutes(0, 0, 0);
  start.setHours(start.getHours() + 1);
  const end = new Date(start.getTime() + 2 * 60 * 60_000);
  return {
    title: "",
    instructions_html: "",
    starts_at: toLocalInput(start.toISOString()),
    ends_at: toLocalInput(end.toISOString()),
    duration_minutes: 60,
    attempts_allowed: 1,
    passing_percent: "40",
    negative_marking: false,
    shuffle_questions: false,
    shuffle_options: false,
  };
}

function toForm(exam: OnlineExam): ExamFormValues {
  return {
    title: exam.title,
    instructions_html: exam.instructions_html ?? "",
    starts_at: toLocalInput(exam.starts_at),
    ends_at: toLocalInput(exam.ends_at),
    duration_minutes: exam.duration_minutes,
    attempts_allowed: exam.attempts_allowed,
    passing_percent: exam.passing_percent,
    negative_marking: exam.negative_marking,
    shuffle_questions: exam.shuffle_questions,
    shuffle_options: exam.shuffle_options,
  };
}

const SERVER_FIELDS = [
  "title",
  "instructions_html",
  "starts_at",
  "ends_at",
  "duration_minutes",
  "attempts_allowed",
  "passing_percent",
] as const;

export function ExamFormSheet({
  exam,
  onClose,
  onCreated,
}: {
  exam: OnlineExam | "new" | null;
  onClose: () => void;
  onCreated?: (exam: OnlineExam) => void;
}) {
  const t = useTranslations("onlineExams");
  const { save } = useExamMutations(exam !== null && exam !== "new" ? exam.id : null);
  const form = useForm<ExamFormValues>({
    resolver: zodResolver(examFormSchema),
    defaultValues: defaults(),
  });
  const editing = exam !== null && exam !== "new" ? exam : null;
  const frozen = (editing?.attempt_count ?? 0) > 0;

  useEffect(() => {
    if (exam === null) return;
    form.reset(exam === "new" ? defaults() : toForm(exam));
  }, [exam, form]);

  const [startsAt, endsAt, duration] = useWatch({
    control: form.control,
    name: ["starts_at", "ends_at", "duration_minutes"],
  });
  const minutes = windowMinutes(startsAt, endsAt);
  const tooLong = Number.isFinite(minutes) && minutes > 0 && duration > minutes;

  return (
    <EntityFormSheet
      open={exam !== null}
      onOpenChange={(open) => !open && onClose()}
      title={editing ? t("edit_exam") : t("add_exam")}
      description={t("exam_form_hint")}
      form={form}
      pending={save.isPending}
      className="sm:max-w-2xl"
      onSubmit={(values) => {
        const body = toExamInput(values);
        if (frozen && editing) {
          // Negative marking is frozen once students have attempted the exam.
          body.negative_marking = editing.negative_marking;
        }
        save.mutate(
          { id: editing?.id ?? null, body },
          {
            onSuccess: (saved) => {
              toast.success(t("exam_saved"));
              onClose();
              if (!editing) onCreated?.(saved);
            },
            onError: (error) => applyServerErrors(error, form.setError, [...SERVER_FIELDS]),
          },
        );
      }}
    >
      <TextField control={form.control} name="title" label={t("exam_title")} required />
      <RichTextField control={form.control} name="instructions_html" label={t("instructions")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="starts_at"
          type="datetime-local"
          label={t("starts_at")}
          required
        />
        <TextField
          control={form.control}
          name="ends_at"
          type="datetime-local"
          label={t("ends_at")}
          required
        />
        <NumberField
          control={form.control}
          name="duration_minutes"
          label={t("duration_minutes")}
          description={tooLong ? t("duration_too_long") : t("duration_hint")}
          min={1}
          max={1440}
          required
        />
        <NumberField
          control={form.control}
          name="attempts_allowed"
          label={t("attempts_allowed")}
          min={1}
          max={20}
          required
        />
        <TextField
          control={form.control}
          name="passing_percent"
          label={t("passing_percent")}
          inputMode="decimal"
          required
        />
      </div>
      <SwitchField
        control={form.control}
        name="negative_marking"
        label={t("negative_marking")}
        description={t("negative_marking_hint")}
        disabled={frozen}
      />
      <SwitchField control={form.control} name="shuffle_questions" label={t("shuffle_questions")} />
      <SwitchField control={form.control} name="shuffle_options" label={t("shuffle_options")} />
    </EntityFormSheet>
  );
}
