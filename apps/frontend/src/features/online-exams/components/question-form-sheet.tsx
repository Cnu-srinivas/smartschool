"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ImagePlus, Loader2, Lock, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useFieldArray, useForm, useWatch, type Control } from "react-hook-form";
import { toast } from "sonner";

import { EntityFormSheet, NumberField, SelectField, applyServerErrors } from "@/components/form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { isApiError } from "@/lib/api-client";

import { OptionSelect } from "@/features/attendance/components/option-select";
import { RichTextField } from "@/features/communications/components/rich-text-editor";

import { onlineExamsApi, useOnlineExamLookups, useQuestionMutations } from "../api";
import {
  MAX_OPTIONS,
  QUESTION_LEVELS,
  QUESTION_TYPES,
  optionProblems,
  questionFormSchema,
  toQuestionInput,
  type Question,
  type QuestionFormValues,
} from "../schemas";

const EMPTY: QuestionFormValues = {
  subject_id: 0,
  class_id: null,
  question_type: "single_choice",
  level: "medium",
  question_html: "",
  explanation_html: "",
  image_file_id: null,
  word_limit: null,
  options: [
    { text: "", is_correct: true },
    { text: "", is_correct: false },
  ],
  true_false_answer: true,
};

function toForm(q: Question): QuestionFormValues {
  return {
    subject_id: q.subject_id,
    class_id: q.class_id,
    question_type: q.question_type,
    level: q.level,
    question_html: q.question_html,
    explanation_html: q.explanation_html ?? "",
    image_file_id: q.image_file_id,
    word_limit: q.word_limit,
    options:
      q.question_type === "single_choice" || q.question_type === "multiple_choice"
        ? q.options.map((o) => ({ text: o.text, is_correct: o.is_correct }))
        : EMPTY.options,
    true_false_answer: q.true_false_answer ?? true,
  };
}

const SERVER_FIELDS = [
  "subject_id",
  "class_id",
  "question_type",
  "level",
  "question_html",
  "explanation_html",
  "word_limit",
] as const;

export function QuestionFormSheet({
  question,
  defaults,
  onClose,
}: {
  /** "new" opens an empty form; a question opens it for editing; null closes it. */
  question: Question | "new" | null;
  defaults?: { subject_id?: number | null; class_id?: number | null };
  onClose: () => void;
}) {
  const t = useTranslations("onlineExams");
  const { save } = useQuestionMutations();
  const form = useForm<QuestionFormValues>({
    resolver: zodResolver(questionFormSchema),
    defaultValues: EMPTY,
  });
  const [image, setImage] = useState<{ id: number; url: string | null } | null>(null);
  const editing = question !== null && question !== "new" ? question : null;
  const locked = editing?.is_locked ?? false;

  useEffect(() => {
    if (question === null) return;
    if (question === "new") {
      form.reset({
        ...EMPTY,
        subject_id: defaults?.subject_id ?? 0,
        class_id: defaults?.class_id ?? null,
      });
      setImage(null);
    } else {
      form.reset(toForm(question));
      setImage(
        question.image_file_id ? { id: question.image_file_id, url: question.image_url } : null,
      );
    }
  }, [question, defaults?.subject_id, defaults?.class_id, form]);

  const type = useWatch({ control: form.control, name: "question_type" });
  const options = useWatch({ control: form.control, name: "options" });
  const problems = useMemo(() => optionProblems(type, options ?? []), [type, options]);

  return (
    <EntityFormSheet
      open={question !== null}
      onOpenChange={(open) => !open && onClose()}
      title={editing ? t("edit_question") : t("add_question")}
      description={t("question_form_hint")}
      form={form}
      pending={save.isPending}
      className="sm:max-w-2xl"
      onSubmit={(values) => {
        if (optionProblems(values.question_type, values.options).length > 0) return;
        save.mutate(
          { id: editing?.id ?? null, body: toQuestionInput(values) },
          {
            onSuccess: () => {
              toast.success(t("question_saved"));
              onClose();
            },
            onError: (error) => applyServerErrors(error, form.setError, [...SERVER_FIELDS]),
          },
        );
      }}
    >
      <QuestionMetaFields control={form.control} locked={locked} />
      <RichTextField
        control={form.control}
        name="question_html"
        label={t("question_text")}
        required
      />
      <QuestionImageInput
        value={image}
        onChange={(next) => {
          setImage(next);
          form.setValue("image_file_id", next?.id ?? null, { shouldDirty: true });
        }}
      />
      {locked ? (
        <Alert>
          <Lock aria-hidden />
          <AlertDescription>{t("question_locked_hint")}</AlertDescription>
        </Alert>
      ) : null}
      {type === "single_choice" || type === "multiple_choice" ? (
        <OptionsEditor control={form.control} type={type} disabled={locked} problems={problems} />
      ) : null}
      {type === "true_false" ? (
        <FormField
          control={form.control}
          name="true_false_answer"
          render={({ field }) => (
            <FormItem>
              <FormLabel>{t("correct_answer")}</FormLabel>
              <FormControl>
                <RadioGroup
                  className="flex gap-6"
                  value={field.value === false ? "false" : "true"}
                  onValueChange={(v) => field.onChange(v === "true")}
                  disabled={locked}
                >
                  {(["true", "false"] as const).map((v) => (
                    <label key={v} className="flex items-center gap-2 text-sm">
                      <RadioGroupItem value={v} />
                      {t(`tf_${v}`)}
                    </label>
                  ))}
                </RadioGroup>
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
      ) : null}
      {type === "descriptive" ? (
        <NumberField
          control={form.control}
          name="word_limit"
          label={t("word_limit")}
          description={t("word_limit_hint")}
          min={1}
          max={5000}
        />
      ) : null}
      <RichTextField
        control={form.control}
        name="explanation_html"
        label={t("explanation")}
        description={t("explanation_hint")}
      />
    </EntityFormSheet>
  );
}

function QuestionMetaFields({
  control,
  locked,
}: {
  control: Control<QuestionFormValues>;
  locked: boolean;
}) {
  const t = useTranslations("onlineExams");
  const lookups = useOnlineExamLookups();
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <SelectField
        control={control}
        name="subject_id"
        label={t("subject")}
        numeric
        required
        placeholder={t("choose_subject")}
        options={(lookups.data?.subjects ?? []).map((s) => ({
          value: String(s.id),
          label: s.name,
        }))}
      />
      <FormField
        control={control}
        name="class_id"
        render={({ field }) => (
          <FormItem>
            <FormLabel>{t("class")}</FormLabel>
            <OptionSelect
              label={t("class")}
              className="sm:w-full"
              allowEmpty
              emptyLabel={t("any_class")}
              options={lookups.data?.classes.map((c) => ({ id: c.id, label: c.name }))}
              value={field.value}
              onChange={field.onChange}
            />
            <FormMessage />
          </FormItem>
        )}
      />
      <SelectField
        control={control}
        name="question_type"
        label={t("question_type")}
        required
        disabled={locked}
        options={QUESTION_TYPES.map((type) => ({ value: type, label: t(`type.${type}`) }))}
      />
      <SelectField
        control={control}
        name="level"
        label={t("level")}
        required
        options={QUESTION_LEVELS.map((level) => ({ value: level, label: t(`level_${level}`) }))}
      />
    </div>
  );
}

export function OptionsEditor({
  control,
  type,
  disabled,
  problems,
}: {
  control: Control<QuestionFormValues>;
  type: "single_choice" | "multiple_choice";
  disabled: boolean;
  problems: readonly string[];
}) {
  const t = useTranslations("onlineExams");
  const { fields, append, remove, update } = useFieldArray({ control, name: "options" });
  const values = useWatch({ control, name: "options" });

  const markCorrect = (index: number, checked: boolean) => {
    if (type === "single_choice") {
      values.forEach((option, i) => update(i, { ...option, is_correct: i === index }));
    } else {
      const current = values[index];
      if (current) update(index, { ...current, is_correct: checked });
    }
  };

  return (
    <fieldset className="grid gap-2" disabled={disabled}>
      <legend className="mb-1 text-sm font-medium">
        {type === "single_choice" ? t("options_single") : t("options_multiple")}
      </legend>
      {fields.map((field, index) => (
        <div key={field.id} className="flex items-start gap-2">
          <Checkbox
            className="mt-2.5"
            checked={values[index]?.is_correct ?? false}
            onCheckedChange={(checked) => markCorrect(index, checked === true)}
            aria-label={t("mark_correct", { n: index + 1 })}
          />
          <FormField
            control={control}
            name={`options.${index}.text`}
            render={({ field: input }) => (
              <FormItem className="flex-1">
                <FormControl>
                  <Input
                    {...input}
                    aria-label={t("option_n", { n: index + 1 })}
                    placeholder={t("option_n", { n: index + 1 })}
                    maxLength={1000}
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t("remove_option", { n: index + 1 })}
            disabled={fields.length <= 2}
            onClick={() => remove(index)}
          >
            <Trash2 aria-hidden />
          </Button>
        </div>
      ))}
      <div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={fields.length >= MAX_OPTIONS}
          onClick={() => append({ text: "", is_correct: false })}
        >
          <Plus data-icon="inline-start" aria-hidden />
          {t("add_option")}
        </Button>
      </div>
      {problems.length > 0 ? (
        <ul className="text-sm text-destructive" role="alert">
          {problems.map((p) => (
            <li key={p}>{t(`option_errors.${p}`)}</li>
          ))}
        </ul>
      ) : null}
    </fieldset>
  );
}

function QuestionImageInput({
  value,
  onChange,
}: {
  value: { id: number; url: string | null } | null;
  onChange: (value: { id: number; url: string | null } | null) => void;
}) {
  const t = useTranslations("onlineExams");
  const tErrors = useTranslations("errors");
  const inputRef = useRef<HTMLInputElement>(null);
  const inputId = useId();
  const [busy, setBusy] = useState(false);

  const onFile = (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    onlineExamsApi
      .uploadImage(file)
      .then((stored) => {
        onChange({ id: stored.file_id, url: stored.url });
        toast.success(t("image_uploaded"));
      })
      .catch((error: unknown) =>
        toast.error(isApiError(error) ? error.message : tErrors("generic")),
      )
      .finally(() => {
        setBusy(false);
        if (inputRef.current) inputRef.current.value = "";
      });
  };

  return (
    <div className="grid gap-2">
      <Label htmlFor={inputId}>{t("question_image")}</Label>
      <input
        id={inputId}
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg,image/gif,image/webp"
        className="sr-only"
        onChange={(event) => onFile(event.target.files?.[0])}
      />
      <div className="flex flex-wrap items-center gap-3">
        {value?.url ? (
          // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
          <img
            src={value.url}
            alt={t("question_image")}
            className="size-20 rounded-md border object-contain"
          />
        ) : null}
        <Button
          type="button"
          variant="outline"
          disabled={busy}
          onClick={() => inputRef.current?.click()}
        >
          {busy ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : (
            <ImagePlus data-icon="inline-start" aria-hidden />
          )}
          {value ? t("replace_image") : t("add_image")}
        </Button>
        {value ? (
          <Button type="button" variant="ghost" size="sm" onClick={() => onChange(null)}>
            <X data-icon="inline-start" aria-hidden />
            {t("remove_image")}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
