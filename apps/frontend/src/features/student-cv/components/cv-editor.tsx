"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Plus, Save, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import {
  useFieldArray,
  useForm,
  type Control,
  type FieldArrayPath,
  type Path,
  type UseFormReturn,
} from "react-hook-form";

import { TextField, TextareaField, applyServerErrors } from "@/components/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";

import {
  EMPTY_CV_FORM,
  MAX_ITEMS,
  cvFormSchema,
  cvFormToBody,
  cvToForm,
  type CvData,
  type CvFormValues,
  type CvSection,
} from "../schemas";

type ListSection = Exclude<CvSection, "objective">;
type ArrayName = FieldArrayPath<CvFormValues>;

interface FieldSpec {
  key: string;
  required?: boolean;
  multiline?: boolean;
}

const SPECS: Record<ListSection, { fields: FieldSpec[]; empty: Record<string, string> }> = {
  education: {
    fields: [
      { key: "course", required: true },
      { key: "institution" },
      { key: "year" },
      { key: "detail", multiline: true },
    ],
    empty: { course: "", institution: "", year: "", detail: "" },
  },
  experience: {
    fields: [
      { key: "organisation", required: true },
      { key: "role" },
      { key: "period" },
      { key: "location" },
      { key: "detail", multiline: true },
    ],
    empty: { organisation: "", role: "", period: "", location: "", detail: "" },
  },
  skills: {
    fields: [{ key: "name", required: true }, { key: "detail" }],
    empty: { name: "", detail: "" },
  },
  achievements: {
    fields: [{ key: "title", required: true }, { key: "year" }, { key: "detail", multiline: true }],
    empty: { title: "", year: "", detail: "" },
  },
  languages: {
    fields: [{ key: "language", required: true }, { key: "proficiency" }],
    empty: { language: "", proficiency: "" },
  },
  hobbies: { fields: [{ key: "value", required: true }], empty: { value: "" } },
  references: {
    fields: [
      { key: "name", required: true },
      { key: "relation" },
      { key: "profession" },
      { key: "contact" },
    ],
    empty: { name: "", relation: "", profession: "", contact: "" },
  },
};

const LIST_SECTIONS: ListSection[] = [
  "education",
  "experience",
  "skills",
  "achievements",
  "languages",
  "hobbies",
  "references",
];

function NotPrinted({ show }: { show: boolean }) {
  const t = useTranslations("studentCv");
  return show ? (
    <Badge variant="outline" className="ms-2">
      {t("not_printed")}
    </Badge>
  ) : null;
}

function RepeatableSection({
  section,
  control,
  readOnly,
  printed,
}: {
  section: ListSection;
  control: Control<CvFormValues>;
  readOnly: boolean;
  printed: boolean;
}) {
  const t = useTranslations("studentCv");
  const spec = SPECS[section];
  const { fields, append, remove } = useFieldArray({ control, name: section as ArrayName });
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="text-base">
          {t(`section_${section}`)}
          <NotPrinted show={!printed} />
        </CardTitle>
        {readOnly ? null : (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={fields.length >= MAX_ITEMS}
            onClick={() => append(spec.empty as never)}
          >
            <Plus aria-hidden />
            {t("add_item")}
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {fields.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("no_items")}</p>
        ) : (
          fields.map((item, index) => (
            <fieldset
              key={item.id}
              className="grid gap-3 rounded-md border p-3 sm:grid-cols-2"
              aria-label={t("item_label", { section: t(`section_${section}`), n: index + 1 })}
            >
              {spec.fields.map((f) => {
                const name = `${section}.${index}.${f.key}` as Path<CvFormValues>;
                const label = t(`field_${section === "hobbies" ? "hobby" : f.key}`);
                return f.multiline ? (
                  <TextareaField
                    key={f.key}
                    control={control}
                    name={name}
                    label={label}
                    rows={2}
                    disabled={readOnly}
                    className="sm:col-span-2"
                  />
                ) : (
                  <TextField
                    key={f.key}
                    control={control}
                    name={name}
                    label={label}
                    required={f.required}
                    disabled={readOnly}
                  />
                );
              })}
              {readOnly ? null : (
                <div className="flex justify-end sm:col-span-2">
                  <Button type="button" variant="ghost" size="sm" onClick={() => remove(index)}>
                    <Trash2 aria-hidden />
                    {t("remove_item")}
                  </Button>
                </div>
              )}
            </fieldset>
          ))
        )}
      </CardContent>
    </Card>
  );
}

export function useCvForm(initial: CvData | undefined): UseFormReturn<CvFormValues> {
  const form = useForm<CvFormValues>({
    resolver: zodResolver(cvFormSchema),
    defaultValues: initial ? cvToForm(initial) : EMPTY_CV_FORM,
  });
  useEffect(() => {
    if (initial) form.reset(cvToForm(initial));
  }, [initial, form]);
  return form;
}

/** Whole-CV editor (staff builder and the student portal). Saving replaces the CV. */
export function CvEditor({
  initial,
  printedSections,
  readOnly = false,
  pending = false,
  onSubmit,
}: {
  initial: CvData;
  /** Sections enabled in CV settings; others are kept but not printed. */
  printedSections: readonly CvSection[];
  readOnly?: boolean;
  pending?: boolean;
  onSubmit: (body: CvData, form: UseFormReturn<CvFormValues>) => void;
}) {
  const t = useTranslations("studentCv");
  const form = useCvForm(initial);
  const printed = new Set(printedSections);
  return (
    <Form {...form}>
      <form
        noValidate
        className="space-y-4"
        onSubmit={form.handleSubmit((values) => onSubmit(cvFormToBody(values), form))}
      >
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {t("section_objective")}
              <NotPrinted show={!printed.has("objective")} />
            </CardTitle>
          </CardHeader>
          <CardContent>
            <TextareaField
              control={form.control}
              name="objective"
              label={t("field_objective")}
              rows={3}
              disabled={readOnly}
            />
          </CardContent>
        </Card>
        {LIST_SECTIONS.map((section) => (
          <RepeatableSection
            key={section}
            section={section}
            control={form.control}
            readOnly={readOnly}
            printed={printed.has(section)}
          />
        ))}
        {readOnly ? null : (
          <div className="sticky bottom-0 flex justify-end border-t bg-background py-3">
            <Button type="submit" disabled={pending}>
              {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Save aria-hidden />}
              {t("save_cv")}
            </Button>
          </div>
        )}
      </form>
    </Form>
  );
}

export function applyCvErrors(error: unknown, form: UseFormReturn<CvFormValues>): boolean {
  return applyServerErrors(error, form.setError, ["objective"]);
}
