"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2, Loader2 } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";

import {
  CheckboxField,
  DateField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { ErrorState } from "@/components/error-state";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { BLOOD_GROUPS, GENDERS, GUARDIAN_RELATIONS } from "@/features/students/schemas";
import { isApiError } from "@/lib/api-client";

import { admissionsApi, usePublicAdmissionForm } from "../api";
import {
  EMPTY_APPLICATION,
  applicationBody,
  buildApplicationSchema,
  type ApplicationValues,
  type ConfigurableField,
  type PublicForm,
  type SubmitResult,
} from "../schemas";

type TextKey = Exclude<ConfigurableField, "photo" | "documents" | "category_id" | "blood_group">;

function ApplyForm({ config, onDone }: { config: PublicForm; onDone: (r: SubmitResult) => void }) {
  const t = useTranslations("admissions");
  const ts = useTranslations("students");
  const schema = useMemo(() => buildApplicationSchema(config.fields), [config.fields]);
  const form = useForm<ApplicationValues>({
    resolver: zodResolver(schema),
    defaultValues: EMPTY_APPLICATION,
  });
  const [photo, setPhoto] = useState<File | null>(null);
  const [documents, setDocuments] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const show = (key: ConfigurableField) => config.fields[key] !== "hidden";
  const required = (key: ConfigurableField) => config.fields[key] === "required";

  const text = (key: TextKey, opts: { area?: boolean; type?: string } = {}) =>
    show(key) ? (
      opts.area ? (
        <TextareaField
          key={key}
          control={form.control}
          name={key}
          label={ts(key)}
          required={required(key)}
          className="sm:col-span-2"
        />
      ) : (
        <TextField
          key={key}
          control={form.control}
          name={key}
          label={ts(key)}
          required={required(key)}
          type={opts.type}
        />
      )
    ) : null;

  const onSubmit = async (values: ApplicationValues) => {
    setError(null);
    setFileError(null);
    if (required("photo") && !photo) return setFileError(t("photo_required"));
    if (required("documents") && documents.length === 0)
      return setFileError(t("documents_required"));
    if (documents.length > config.max_documents)
      return setFileError(t("too_many_documents", { max: config.max_documents }));
    setPending(true);
    try {
      const result = await admissionsApi.submit(applicationBody(values), photo, documents);
      onDone(result);
    } catch (e) {
      const applied = applyServerErrors(
        e,
        form.setError,
        Object.keys(EMPTY_APPLICATION) as (keyof ApplicationValues)[],
      );
      if (!applied) setError(isApiError(e) ? e.message : t("submit_failed"));
    } finally {
      setPending(false);
    }
  };

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="space-y-6">
        {config.instructions ? (
          <Alert>
            <AlertTitle>{t("instructions")}</AlertTitle>
            <AlertDescription className="whitespace-pre-line">
              {config.instructions}
            </AlertDescription>
          </Alert>
        ) : null}
        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-2 font-semibold">{t("applicant")}</legend>
          <SelectField
            control={form.control}
            name="class_section_id"
            label={t("class_applied")}
            numeric
            required
            options={config.class_sections.map((c) => ({ value: String(c.id), label: c.name }))}
          />
          <TextField control={form.control} name="first_name" label={ts("first_name")} required />
          {text("middle_name")}
          {text("last_name")}
          <SelectField
            control={form.control}
            name="gender"
            label={ts("gender")}
            required
            options={GENDERS.map((g) => ({ value: g, label: ts(`gender_${g}`) }))}
          />
          <DateField
            control={form.control}
            name="date_of_birth"
            label={ts("date_of_birth")}
            required
          />
          {show("blood_group") ? (
            <SelectField
              control={form.control}
              name="blood_group"
              label={ts("blood_group")}
              required={required("blood_group")}
              options={BLOOD_GROUPS.map((b) => ({ value: b, label: b }))}
            />
          ) : null}
          {show("category_id") ? (
            <SelectField
              control={form.control}
              name="category_id"
              label={ts("category")}
              numeric
              required={required("category_id")}
              options={config.categories.map((c) => ({ value: String(c.id), label: c.name }))}
            />
          ) : null}
          {text("religion")}
          {text("caste")}
          {text("national_id_no")}
          {text("previous_school")}
          {text("mobile_no", { type: "tel" })}
          {text("email", { type: "email" })}
          {text("city")}
          {text("state")}
          {text("postal_code")}
          {text("current_address", { area: true })}
          {text("permanent_address", { area: true })}
        </fieldset>
        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-2 font-semibold">{t("parents")}</legend>
          {text("father_name")}
          {text("father_phone", { type: "tel" })}
          {text("father_occupation")}
          {text("mother_name")}
          {text("mother_phone", { type: "tel" })}
          {text("mother_occupation")}
          <SelectField
            control={form.control}
            name="guardian_is"
            label={ts("guardian_is")}
            options={GUARDIAN_RELATIONS.map((r) => ({ value: r, label: ts(`relation_${r}`) }))}
          />
          {text("guardian_name")}
          {text("guardian_relation")}
          {text("guardian_phone", { type: "tel" })}
          {text("guardian_email", { type: "email" })}
          {text("guardian_occupation")}
          {text("guardian_address", { area: true })}
        </fieldset>
        {show("photo") || (show("documents") && config.max_documents > 0) ? (
          <fieldset className="grid gap-4 sm:grid-cols-2">
            <legend className="mb-2 font-semibold">{t("uploads")}</legend>
            {show("photo") ? (
              <div className="grid gap-1">
                <Label htmlFor="apply-photo">
                  {t("photo")}{" "}
                  {required("photo") ? <span className="text-destructive">*</span> : null}
                </Label>
                <Input
                  id="apply-photo"
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
                />
              </div>
            ) : null}
            {show("documents") && config.max_documents > 0 ? (
              <div className="grid gap-1">
                <Label htmlFor="apply-docs">
                  {t("documents", { max: config.max_documents })}{" "}
                  {required("documents") ? <span className="text-destructive">*</span> : null}
                </Label>
                <Input
                  id="apply-docs"
                  type="file"
                  multiple
                  accept=".pdf,.jpg,.jpeg,.png,.doc,.docx"
                  onChange={(e) => setDocuments(Array.from(e.target.files ?? []))}
                />
              </div>
            ) : null}
            {fileError ? (
              <p className="text-sm text-destructive sm:col-span-2" role="alert">
                {fileError}
              </p>
            ) : null}
          </fieldset>
        ) : null}
        {config.terms ? (
          <p className="text-sm whitespace-pre-line text-muted-foreground">{config.terms}</p>
        ) : null}
        <CheckboxField control={form.control} name="accept_terms" label={t("accept_terms")} />
        {/* Honeypot: hidden from people, tempting for bots. */}
        <div aria-hidden className="absolute -start-[9999px] h-0 overflow-hidden">
          <label htmlFor="apply-website">Website</label>
          <input
            id="apply-website"
            tabIndex={-1}
            autoComplete="off"
            {...form.register("website")}
          />
        </div>
        {error ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        <Button type="submit" disabled={pending}>
          {pending ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : null}
          {t("submit_application")}
        </Button>
      </form>
    </Form>
  );
}

export function PublicApplyPage() {
  const t = useTranslations("admissions");
  const query = usePublicAdmissionForm();
  const [result, setResult] = useState<SubmitResult | null>(null);

  let body;
  if (query.isPending) body = <Skeleton className="h-96 w-full" />;
  else if (query.isError) body = <ErrorState error={query.error} title={t("unavailable")} />;
  else if (result)
    body = (
      <Alert>
        <CheckCircle2 aria-hidden />
        <AlertTitle>{t("submitted_title")}</AlertTitle>
        <AlertDescription className="space-y-2">
          <p>{t("submitted_body")}</p>
          <p className="font-mono text-lg" dir="ltr">
            {result.reference_no}
          </p>
          <Link href="/apply/status" className="underline">
            {t("check_status")}
          </Link>
        </AlertDescription>
      </Alert>
    );
  else if (!query.data.is_open)
    body = (
      <Alert>
        <AlertTitle>{t("closed")}</AlertTitle>
      </Alert>
    );
  else body = <ApplyForm config={query.data} onDone={setResult} />;

  return (
    <Card className="w-full max-w-3xl">
      <CardHeader>
        <CardTitle>{t("apply_title")}</CardTitle>
        <CardDescription>
          {query.data?.academic_year
            ? t("apply_description", { year: query.data.academic_year.name })
            : null}{" "}
          <Link href="/apply/status" className="underline">
            {t("check_status")}
          </Link>
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}
