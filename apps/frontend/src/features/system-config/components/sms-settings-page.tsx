"use client";

import { Info, Loader2, Save, Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Can, usePermission } from "@/lib/permissions";

import { useSmsSettings, useTestSms, useUpdateSmsSettings } from "../api";
import { PHONE_RE, normalisePhone, type SmsSettings, type SmsSettingsUpdate } from "../schemas";
import { SecretBadge } from "./secret-badge";

export interface SmsDraft {
  enabled: boolean;
  provider: string;
  values: Record<string, string>;
  clear: Record<string, boolean>;
}

function toDraft(settings: SmsSettings): SmsDraft {
  const provider = settings.provider ?? settings.providers[0]?.key ?? "console";
  const values: Record<string, string> = {};
  for (const [key, options] of Object.entries(settings.options)) {
    for (const [name, value] of Object.entries(options)) values[`${key}.${name}`] = value;
  }
  return { enabled: settings.enabled, provider, values, clear: {} };
}

/** Builds the PUT body: non-secret fields always, secrets only when typed or cleared. */
export function draftToUpdate(settings: SmsSettings, draft: SmsDraft): SmsSettingsUpdate {
  const provider = settings.providers.find((p) => p.key === draft.provider);
  const values: Record<string, string> = {};
  for (const field of provider?.fields ?? []) {
    const id = `${draft.provider}.${field.name}`;
    const value = (draft.values[id] ?? "").trim();
    if (field.secret) {
      if (draft.clear[id]) values[field.name] = "";
      else if (value) values[field.name] = value;
    } else {
      values[field.name] = value;
    }
  }
  return { enabled: draft.enabled, provider: draft.provider, values };
}

/** Required fields still missing (secrets count as present when already stored). */
export function missingFields(settings: SmsSettings, draft: SmsDraft): string[] {
  if (!draft.enabled) return [];
  const provider = settings.providers.find((p) => p.key === draft.provider);
  return (provider?.fields ?? [])
    .filter((field) => field.required)
    .filter((field) => {
      const id = `${draft.provider}.${field.name}`;
      if ((draft.values[id] ?? "").trim()) return false;
      if (field.secret)
        return draft.clear[id] || !settings.secrets[draft.provider]?.[field.name]?.is_set;
      return true;
    })
    .map((field) => field.label);
}

export function SmsSettingsForm({ settings }: { settings: SmsSettings }) {
  const t = useTranslations("systemConfig");
  const canEdit = usePermission("sms_setting", "edit");
  const mutation = useUpdateSmsSettings();
  const [draft, setDraft] = useState<SmsDraft>(() => toDraft(settings));
  useEffect(() => setDraft(toDraft(settings)), [settings]);
  const provider = useMemo(
    () => settings.providers.find((p) => p.key === draft.provider),
    [settings.providers, draft.provider],
  );
  const missing = missingFields(settings, draft);
  const canStoreSecrets = settings.secret_storage === "database";
  const disabled = !canEdit || mutation.isPending;

  return (
    <form
      className="space-y-4"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (missing.length > 0) return;
        mutation.mutate(draftToUpdate(settings, draft), {
          onSuccess: () => toast.success(t("saved")),
        });
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle>{t("sms_gateway")}</CardTitle>
          <CardDescription>{t("sms_gateway_description")}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center justify-between gap-4 rounded-lg border p-3">
            <div className="space-y-0.5">
              <Label htmlFor="sms-enabled">{t("use_saved_gateway")}</Label>
              <p className="text-sm text-muted-foreground">{t("use_saved_gateway_hint")}</p>
            </div>
            <Switch
              id="sms-enabled"
              checked={draft.enabled}
              disabled={disabled}
              onCheckedChange={(enabled) => setDraft({ ...draft, enabled })}
            />
          </div>
          <div className="max-w-sm space-y-1">
            <Label htmlFor="sms-provider">{t("sms_provider")}</Label>
            <Select
              value={draft.provider}
              disabled={disabled}
              onValueChange={(value) => setDraft({ ...draft, provider: value })}
            >
              <SelectTrigger id="sms-provider" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {settings.providers.map((p) => (
                  <SelectItem key={p.key} value={p.key}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {provider && provider.fields.length > 0 ? (
            <div className="grid gap-4 sm:grid-cols-2">
              {provider.fields.map((field) => {
                const id = `${provider.key}.${field.name}`;
                const state = settings.secrets[provider.key]?.[field.name];
                return (
                  <div key={id} className="space-y-1">
                    <Label htmlFor={`sms-${id}`}>
                      {field.label}
                      {field.required ? (
                        <span className="text-destructive" aria-hidden>
                          *
                        </span>
                      ) : null}
                    </Label>
                    <Input
                      id={`sms-${id}`}
                      dir="ltr"
                      type={field.secret ? "password" : "text"}
                      autoComplete={field.secret ? "new-password" : "off"}
                      value={draft.values[id] ?? ""}
                      disabled={
                        disabled || (field.secret && (!canStoreSecrets || Boolean(draft.clear[id])))
                      }
                      onChange={(event) =>
                        setDraft({
                          ...draft,
                          values: { ...draft.values, [id]: event.target.value },
                        })
                      }
                    />
                    {field.secret ? (
                      <div className="flex flex-wrap items-center gap-3 pt-1">
                        <SecretBadge
                          isSet={state?.is_set ?? false}
                          source={state?.source ?? null}
                        />
                        {state?.source === "database" ? (
                          <label className="flex items-center gap-2 text-sm">
                            <Checkbox
                              checked={Boolean(draft.clear[id])}
                              disabled={disabled}
                              onCheckedChange={(checked) =>
                                setDraft({
                                  ...draft,
                                  clear: { ...draft.clear, [id]: checked === true },
                                })
                              }
                            />
                            {t("remove_stored_secret")}
                          </label>
                        ) : null}
                        <p className="w-full text-xs text-muted-foreground">
                          {canStoreSecrets
                            ? t("secret_write_only_hint")
                            : t("secret_env_only_hint", { name: field.env_var ?? "" })}
                        </p>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">{t("provider_no_fields")}</p>
          )}
          {missing.length > 0 ? (
            <p role="alert" className="text-sm text-destructive">
              {t("missing_fields", { fields: missing.join(", ") })}
            </p>
          ) : null}
        </CardContent>
      </Card>
      <Can perm="sms_setting:edit">
        <div className="flex justify-end">
          <Button type="submit" disabled={mutation.isPending || missing.length > 0}>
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
  );
}

function TestSmsCard() {
  const t = useTranslations("systemConfig");
  const [to, setTo] = useState("");
  const [message, setMessage] = useState("");
  const mutation = useTestSms();
  const phone = normalisePhone(to);
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("send_test_sms")}</CardTitle>
        <CardDescription>{t("send_test_sms_description")}</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            mutation.mutate(
              { to: phone, message: message.trim() || undefined },
              { onSuccess: (result) => toast.success(result.detail) },
            );
          }}
        >
          <div className="max-w-sm space-y-1">
            <Label htmlFor="test-sms-to">{t("recipient_phone")}</Label>
            <Input
              id="test-sms-to"
              dir="ltr"
              inputMode="tel"
              placeholder="+15551234567"
              value={to}
              onChange={(event) => setTo(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="test-sms-message">{t("test_message")}</Label>
            <Textarea
              id="test-sms-message"
              maxLength={300}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
            />
          </div>
          <Button
            type="submit"
            variant="outline"
            disabled={!PHONE_RE.test(phone) || mutation.isPending}
          >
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

export function SmsSettingsPage() {
  const t = useTranslations("systemConfig");
  const query = useSmsSettings();
  return (
    <RequirePermission perm="sms_setting:view">
      <PageHeader title={t("sms_title")} description={t("sms_description")} />
      {query.isPending ? (
        <div className="space-y-4" aria-busy>
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-80 w-full" />
        </div>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="space-y-4">
          <Alert>
            <Info aria-hidden />
            <AlertTitle>{t(`sms_source_${query.data.effective_source}`)}</AlertTitle>
            <AlertDescription>
              {t("sms_env_fallback", { provider: query.data.env_provider })}
            </AlertDescription>
          </Alert>
          <SmsSettingsForm settings={query.data} />
          <Can perm="sms_setting:edit">
            <TestSmsCard />
          </Can>
        </div>
      )}
    </RequirePermission>
  );
}
