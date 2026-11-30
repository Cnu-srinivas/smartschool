"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Info, Loader2, Save, Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import {
  CheckboxField,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Can, usePermission } from "@/lib/permissions";

import { useEmailSettings, useTestEmail, useUpdateEmailSettings } from "../api";
import {
  SMTP_SECURITY,
  emailToForm,
  formToEmailUpdate,
  makeEmailSettingsSchema,
  type EmailSettings,
  type EmailSettingsFormValues,
} from "../schemas";
import { SecretBadge } from "./secret-badge";

const SERVER_FIELDS = [
  "host",
  "port",
  "username",
  "password",
  "from_name",
  "from_address",
  "reply_to",
  "timeout_seconds",
] as const;

export function EmailSettingsForm({ settings }: { settings: EmailSettings }) {
  const t = useTranslations("systemConfig");
  const canEdit = usePermission("email_setting", "edit");
  const mutation = useUpdateEmailSettings();
  const schema = useMemo(() => makeEmailSettingsSchema(t("invalid_host")), [t]);
  const form = useForm<EmailSettingsFormValues>({
    resolver: zodResolver(schema),
    defaultValues: emailToForm(settings),
  });
  useEffect(() => {
    form.reset(emailToForm(settings));
  }, [settings, form]);
  const clearPassword = useWatch({ control: form.control, name: "clear_password" });
  const canStoreSecrets = settings.secret_storage === "database";
  const disabled = !canEdit || mutation.isPending;

  const onSubmit = (values: EmailSettingsFormValues) =>
    mutation.mutate(formToEmailUpdate(values), {
      onSuccess: () => toast.success(t("saved")),
      onError: (error) => applyServerErrors(error, form.setError, SERVER_FIELDS),
    });

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle>{t("smtp_account")}</CardTitle>
            <CardDescription>{t("smtp_account_description")}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <SwitchField
              control={form.control}
              name="enabled"
              label={t("use_saved_account")}
              description={t("use_saved_account_hint")}
              disabled={disabled}
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField
                control={form.control}
                name="host"
                label={t("smtp_host")}
                required
                dir="ltr"
                autoComplete="off"
                disabled={disabled}
              />
              <div className="grid grid-cols-2 gap-4">
                <NumberField
                  control={form.control}
                  name="port"
                  label={t("smtp_port")}
                  required
                  min={1}
                  max={65535}
                  disabled={disabled}
                />
                <SelectField
                  control={form.control}
                  name="security"
                  label={t("smtp_security")}
                  options={SMTP_SECURITY.map((value) => ({
                    value,
                    label: t(`security_${value}`),
                  }))}
                  disabled={disabled}
                />
              </div>
              <TextField
                control={form.control}
                name="username"
                label={t("smtp_username")}
                dir="ltr"
                autoComplete="off"
                disabled={disabled}
              />
              <div className="space-y-2">
                <TextField
                  control={form.control}
                  name="password"
                  type="password"
                  autoComplete="new-password"
                  label={t("smtp_password")}
                  description={
                    canStoreSecrets
                      ? t("secret_write_only_hint")
                      : t("secret_env_only_hint", { name: "SMTP_PASSWORD" })
                  }
                  disabled={disabled || !canStoreSecrets || clearPassword}
                />
                <div className="flex flex-wrap items-center gap-3">
                  <SecretBadge isSet={settings.password_set} source={settings.password_source} />
                  {settings.password_source === "database" ? (
                    <CheckboxField
                      control={form.control}
                      name="clear_password"
                      label={t("remove_stored_secret")}
                      disabled={disabled}
                    />
                  ) : null}
                </div>
              </div>
              <TextField
                control={form.control}
                name="from_name"
                label={t("from_name")}
                required
                disabled={disabled}
              />
              <TextField
                control={form.control}
                name="from_address"
                label={t("from_address")}
                type="email"
                dir="ltr"
                required
                disabled={disabled}
              />
              <TextField
                control={form.control}
                name="reply_to"
                label={t("reply_to")}
                type="email"
                dir="ltr"
                disabled={disabled}
              />
              <NumberField
                control={form.control}
                name="timeout_seconds"
                label={t("timeout_seconds")}
                min={5}
                max={120}
                disabled={disabled}
              />
            </div>
          </CardContent>
        </Card>
        <Can perm="email_setting:edit">
          <div className="flex justify-end">
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Save aria-hidden />
              )}
              {t("save")}
            </Button>
          </div>
        </Can>
      </form>
    </Form>
  );
}

function EffectiveSource({ settings }: { settings: EmailSettings }) {
  const t = useTranslations("systemConfig");
  return (
    <Alert>
      <Info aria-hidden />
      <AlertTitle>{t(`email_source_${settings.effective_source}`)}</AlertTitle>
      <AlertDescription>
        {t("env_fallback", {
          host: `${settings.env.host}:${settings.env.port}`,
          from: settings.env.from_address,
        })}
      </AlertDescription>
    </Alert>
  );
}

function TestEmailCard() {
  const t = useTranslations("systemConfig");
  const [to, setTo] = useState("");
  const mutation = useTestEmail();
  const valid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to.trim());
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("send_test_email")}</CardTitle>
        <CardDescription>{t("send_test_email_description")}</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-2 sm:flex-row sm:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            mutation.mutate(to.trim(), {
              onSuccess: (result) => toast.success(result.detail),
            });
          }}
        >
          <div className="flex-1 space-y-1">
            <Label htmlFor="test-email-to">{t("recipient_email")}</Label>
            <Input
              id="test-email-to"
              type="email"
              dir="ltr"
              value={to}
              onChange={(event) => setTo(event.target.value)}
            />
          </div>
          <Button type="submit" variant="outline" disabled={!valid || mutation.isPending}>
            {mutation.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Send aria-hidden />
            )}
            {t("send_test")}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export function EmailSettingsPage() {
  const t = useTranslations("systemConfig");
  const query = useEmailSettings();
  return (
    <RequirePermission perm="email_setting:view">
      <PageHeader title={t("email_title")} description={t("email_description")} />
      {query.isPending ? (
        <div className="space-y-4" aria-busy>
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="space-y-4">
          <EffectiveSource settings={query.data} />
          <EmailSettingsForm settings={query.data} />
          <Can perm="email_setting:edit">
            <TestEmailCard />
          </Can>
        </div>
      )}
    </RequirePermission>
  );
}
