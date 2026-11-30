"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { DateField, TextField } from "@/components/form";
import { DateText } from "@/components/date-text";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { isApiError } from "@/lib/api-client";

import { admissionsApi } from "../api";
import { statusCheckSchema, type PublicStatus, type StatusCheckValues } from "../schemas";

export function PublicStatusPage() {
  const t = useTranslations("admissions");
  const form = useForm<StatusCheckValues>({
    resolver: zodResolver(statusCheckSchema),
    defaultValues: { reference_no: "", date_of_birth: "" },
  });
  const [result, setResult] = useState<PublicStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const onSubmit = async (values: StatusCheckValues) => {
    setError(null);
    setResult(null);
    setPending(true);
    try {
      setResult(await admissionsApi.status(values));
    } catch (e) {
      setError(isApiError(e) ? e.message : t("submit_failed"));
    } finally {
      setPending(false);
    }
  };

  return (
    <Card className="w-full max-w-md">
      <CardHeader>
        <CardTitle>{t("status_title")}</CardTitle>
        <CardDescription>{t("status_description")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
            <TextField
              control={form.control}
              name="reference_no"
              label={t("reference_no")}
              required
              dir="ltr"
              autoComplete="off"
            />
            <DateField
              control={form.control}
              name="date_of_birth"
              label={t("date_of_birth")}
              required
            />
            <Button type="submit" disabled={pending}>
              {pending ? (
                <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
              ) : null}
              {t("check_status")}
            </Button>
          </form>
        </Form>
        {error ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        {result ? (
          <dl className="grid gap-2 rounded-md border p-4 text-sm" aria-live="polite">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-muted-foreground">{t("status")}</dt>
              <dd>
                <StatusBadge
                  status={result.status}
                  label={t(`status_${result.status}`)}
                  tone={
                    result.status === "approved"
                      ? "success"
                      : result.status === "rejected"
                        ? "danger"
                        : "warning"
                  }
                />
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted-foreground">{t("applicant")}</dt>
              <dd>{result.applicant_name}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted-foreground">{t("class_applied")}</dt>
              <dd>{result.class_section}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted-foreground">{t("submitted_at")}</dt>
              <dd>
                <DateText value={result.submitted_at} withTime />
              </dd>
            </div>
            {result.admission_no ? (
              <div className="flex justify-between gap-2">
                <dt className="text-muted-foreground">{t("admission_no")}</dt>
                <dd>{result.admission_no}</dd>
              </div>
            ) : null}
            {result.rejection_reason ? (
              <div className="grid gap-1">
                <dt className="text-muted-foreground">{t("rejection_reason")}</dt>
                <dd>{result.rejection_reason}</dd>
              </div>
            ) : null}
          </dl>
        ) : null}
        <Link href="/apply" className="text-sm underline">
          {t("back_to_form")}
        </Link>
      </CardContent>
    </Card>
  );
}
