"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { NumberField, SwitchField, TextareaField } from "@/components/form";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useAllClassSections } from "@/features/academics/api";
import { CheckboxListField } from "@/features/academics/components/pickers";

import { admissionsApi, useAdmissionMutation, useAdmissionSettings } from "../api";
import {
  CONFIGURABLE_FIELDS,
  settingsSchema,
  type AdmissionSettings,
  type FieldMode,
  type SettingsValues,
} from "../schemas";

function SettingsForm({ settings }: { settings: AdmissionSettings }) {
  const t = useTranslations("admissions");
  const ts = useTranslations("students");
  const classSections = useAllClassSections();
  const save = useAdmissionMutation(admissionsApi.updateSettings);
  const form = useForm<SettingsValues>({ resolver: zodResolver(settingsSchema) });
  useEffect(() => {
    form.reset({
      is_open: settings.is_open,
      instructions: settings.instructions ?? "",
      terms: settings.terms ?? "",
      max_documents: settings.max_documents,
      class_section_ids: settings.class_section_ids,
      fields: settings.fields,
    });
  }, [settings, form]);
  const fields = form.watch("fields") ?? {};
  const label = (key: string) =>
    key === "photo" ? t("photo") : key === "documents" ? t("documents_title") : ts(key);

  return (
    <Form {...form}>
      <form
        noValidate
        className="space-y-4"
        onSubmit={form.handleSubmit((v) =>
          save.mutate(
            { ...v, instructions: v.instructions || null, terms: v.terms || null },
            { onSuccess: () => toast.success(t("settings_saved")) },
          ),
        )}
      >
        <Card>
          <CardHeader>
            <CardTitle>{t("settings_general")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            <SwitchField
              control={form.control}
              name="is_open"
              label={t("form_open")}
              description={t("form_open_hint")}
            />
            <TextareaField
              control={form.control}
              name="instructions"
              label={t("instructions")}
              rows={4}
            />
            <TextareaField control={form.control} name="terms" label={t("terms")} rows={4} />
            <NumberField
              control={form.control}
              name="max_documents"
              label={t("max_documents")}
              min={0}
              max={10}
            />
            <CheckboxListField
              control={form.control}
              name="class_section_ids"
              label={t("open_classes")}
              description={t("open_classes_hint")}
              options={classSections.data?.map((c) => ({ value: c.id, label: c.label }))}
              loading={classSections.isPending}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{t("form_fields")}</CardTitle>
            <CardDescription>{t("form_fields_hint")}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {CONFIGURABLE_FIELDS.map((key) => (
              <div
                key={key}
                className="flex items-center justify-between gap-2 rounded-md border p-2"
              >
                <span className="text-sm">{label(key)}</span>
                <Select
                  value={fields[key] ?? "optional"}
                  onValueChange={(v) =>
                    form.setValue(`fields.${key}`, v as FieldMode, { shouldDirty: true })
                  }
                >
                  <SelectTrigger size="sm" className="w-32" aria-label={label(key)}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="hidden">{t("mode_hidden")}</SelectItem>
                    <SelectItem value="optional">{t("mode_optional")}</SelectItem>
                    <SelectItem value="required">{t("mode_required")}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            ))}
          </CardContent>
        </Card>
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("save_settings")}
          </Button>
        </div>
      </form>
    </Form>
  );
}

export function AdmissionSettingsPage() {
  const t = useTranslations("admissions");
  const query = useAdmissionSettings();
  return (
    <RequirePermission perm="online_admission:edit">
      <PageHeader title={t("settings_title")} description={t("settings_description")} />
      {query.isPending ? (
        <Skeleton className="h-96 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <SettingsForm settings={query.data} />
      )}
    </RequirePermission>
  );
}
