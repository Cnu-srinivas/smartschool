"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Save } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useMemo } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { LOCALES } from "@/i18n/config";
import { formatDate } from "@/lib/format";
import { usePermission } from "@/lib/permissions";

import { useUpdateSettings } from "../api";
import {
  COMMON_CURRENCIES,
  DATE_FORMATS,
  WEEK_DAYS,
  attendanceModes,
  currencyPositions,
  formToSettingsUpdate,
  settingsFormSchema,
  settingsToForm,
  toDateFnsPattern,
  type SchoolSettings,
  type SettingsFormValues,
} from "../schemas";
import { LogoUploader } from "./logo-uploader";

const FIELD_NAMES = [
  "name",
  "code",
  "address",
  "phone",
  "email",
  "website",
  "currency_code",
  "currency_symbol",
  "timezone",
  "date_format",
  "locale",
] as const;

function timeZones(current: string): string[] {
  try {
    const zones = Intl.supportedValuesOf("timeZone");
    return zones.includes(current) ? zones : [current, ...zones];
  } catch {
    return [current];
  }
}

const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1);

export function SettingsForm({ settings }: { settings: SchoolSettings }) {
  const t = useTranslations("settings");
  const canEdit = usePermission("general_setting", "edit");
  const mutation = useUpdateSettings();
  const form = useForm<SettingsFormValues>({
    resolver: zodResolver(settingsFormSchema),
    defaultValues: settingsToForm(settings),
  });

  useEffect(() => {
    form.reset(settingsToForm(settings));
  }, [settings, form]);

  const zones = useMemo(
    () => timeZones(settings.timezone).map((zone) => ({ value: zone, label: zone })),
    [settings.timezone],
  );
  const currencyOptions = useMemo(() => {
    const codes = new Set<string>([...COMMON_CURRENCIES, settings.currency_code]);
    return [...codes].map((code) => ({ value: code, label: code }));
  }, [settings.currency_code]);
  const sampleDate = useMemo(() => new Date(2025, 0, 31), []);
  const monthName = (month: number) =>
    new Date(2025, month - 1, 1).toLocaleString(undefined, { month: "long" });
  const disabled = !canEdit || mutation.isPending;

  const onSubmit = (values: SettingsFormValues) =>
    mutation.mutate(formToSettingsUpdate(values), {
      onSuccess: () => toast.success(t("saved")),
      onError: (error) => {
        applyServerErrors(error, form.setError, FIELD_NAMES);
      },
    });

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="space-y-4">
        <Tabs defaultValue="general">
          <TabsList className="flex-wrap">
            <TabsTrigger value="general">{t("tab_general")}</TabsTrigger>
            <TabsTrigger value="localization">{t("tab_localization")}</TabsTrigger>
            <TabsTrigger value="academic">{t("tab_academic")}</TabsTrigger>
            <TabsTrigger value="access">{t("tab_access")}</TabsTrigger>
          </TabsList>

          <TabsContent
            value="general"
            forceMount
            className="space-y-4 data-[state=inactive]:hidden"
          >
            <Card>
              <CardHeader>
                <CardTitle>{t("school_profile")}</CardTitle>
                <CardDescription>{t("school_profile_description")}</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4 md:grid-cols-2">
                <TextField
                  control={form.control}
                  name="name"
                  label={t("school_name")}
                  required
                  disabled={disabled}
                />
                <TextField
                  control={form.control}
                  name="code"
                  label={t("school_code")}
                  disabled={disabled}
                />
                <TextField
                  control={form.control}
                  name="email"
                  type="email"
                  label={t("email")}
                  disabled={disabled}
                  dir="ltr"
                />
                <TextField
                  control={form.control}
                  name="phone"
                  type="tel"
                  label={t("phone")}
                  disabled={disabled}
                  dir="ltr"
                />
                <TextField
                  control={form.control}
                  name="website"
                  type="url"
                  label={t("website")}
                  disabled={disabled}
                  dir="ltr"
                />
                <TextareaField
                  control={form.control}
                  name="address"
                  label={t("address")}
                  disabled={disabled}
                  className="md:col-span-2"
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>{t("logo")}</CardTitle>
              </CardHeader>
              <CardContent>
                <LogoUploader logoUrl={settings.logo_url} disabled={!canEdit} />
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="localization" forceMount className="data-[state=inactive]:hidden">
            <Card>
              <CardHeader>
                <CardTitle>{t("localization")}</CardTitle>
                <CardDescription>{t("localization_description")}</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4 md:grid-cols-2">
                <SelectField
                  control={form.control}
                  name="currency_code"
                  label={t("currency")}
                  options={currencyOptions}
                  required
                  disabled={disabled}
                />
                <TextField
                  control={form.control}
                  name="currency_symbol"
                  label={t("currency_symbol")}
                  required
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="currency_position"
                  label={t("currency_symbol_placement")}
                  options={currencyPositions.map((v) => ({ value: v, label: t(`placement_${v}`) }))}
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="timezone"
                  label={t("timezone")}
                  options={zones}
                  required
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="date_format"
                  label={t("date_format")}
                  options={DATE_FORMATS.map((f) => ({
                    value: f,
                    label: `${f} — ${formatDate(sampleDate, toDateFnsPattern(f))}`,
                  }))}
                  required
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="locale"
                  label={t("default_locale")}
                  options={LOCALES.map((code) => ({ value: code, label: t(`locale_${code}`) }))}
                  disabled={disabled}
                />
                <SwitchField
                  control={form.control}
                  name="is_rtl"
                  label={t("is_rtl")}
                  description={t("is_rtl_hint")}
                  disabled={disabled}
                />
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="academic" forceMount className="data-[state=inactive]:hidden">
            <Card>
              <CardHeader>
                <CardTitle>{t("academic")}</CardTitle>
                <CardDescription>
                  {t.rich("academic_description", {
                    year: settings.current_academic_year?.name ?? "—",
                    link: (chunks) => (
                      <Link
                        href="/admin/settings/academic-years"
                        className="text-primary underline-offset-4 hover:underline"
                      >
                        {chunks}
                      </Link>
                    ),
                  })}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4 md:grid-cols-2">
                <SelectField
                  control={form.control}
                  name="attendance_mode"
                  label={t("attendance_mode")}
                  description={t("attendance_mode_hint")}
                  options={attendanceModes.map((v) => ({ value: v, label: t(`attendance_${v}`) }))}
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="start_month"
                  label={t("start_month")}
                  numeric
                  options={MONTHS.map((m) => ({ value: String(m), label: monthName(m) }))}
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="week_start_day"
                  label={t("week_start")}
                  numeric
                  options={WEEK_DAYS.map((d) => ({ value: String(d), label: t(`weekday_${d}`) }))}
                  disabled={disabled}
                />
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="access" forceMount className="data-[state=inactive]:hidden">
            <Card>
              <CardHeader>
                <CardTitle>{t("access")}</CardTitle>
                <CardDescription>
                  {t.rich("access_description", {
                    link: (chunks) => (
                      <Link
                        href="/admin/settings/modules"
                        className="text-primary underline-offset-4 hover:underline"
                      >
                        {chunks}
                      </Link>
                    ),
                  })}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3 md:grid-cols-2">
                <SwitchField
                  control={form.control}
                  name="student_panel_login"
                  label={t("student_panel_login")}
                  description={t("student_panel_login_hint")}
                  disabled={disabled}
                />
                <SwitchField
                  control={form.control}
                  name="parent_panel_login"
                  label={t("parent_panel_login")}
                  description={t("parent_panel_login_hint")}
                  disabled={disabled}
                />
                <SwitchField
                  control={form.control}
                  name="maintenance_mode"
                  label={t("maintenance_mode")}
                  description={t("maintenance_mode_hint")}
                  disabled={disabled}
                />
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {canEdit ? (
          <div className="sticky bottom-0 flex justify-end gap-2 border-t bg-background/95 py-3 backdrop-blur">
            <Button
              type="button"
              variant="outline"
              disabled={!form.formState.isDirty || mutation.isPending}
              onClick={() => form.reset(settingsToForm(settings))}
            >
              {t("discard")}
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? (
                <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
              ) : (
                <Save data-icon="inline-start" aria-hidden />
              )}
              {t("save")}
            </Button>
          </div>
        ) : null}
      </form>
    </Form>
  );
}
