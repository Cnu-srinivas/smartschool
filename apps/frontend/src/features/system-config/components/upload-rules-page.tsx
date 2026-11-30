"use client";

import { Loader2, RotateCcw, Save, ShieldAlert } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Can, usePermission } from "@/lib/permissions";

import { useResetUploadRule, useUpdateUploadRule, useUploadRules } from "../api";
import type { UploadRule } from "../schemas";

const KB = 1024;

/** Whole kilobytes for the size input (the API works in bytes). */
export function bytesToKb(bytes: number): string {
  return String(Math.floor(bytes / KB));
}

/** Validates the KB input against the server ceiling; returns bytes or an error key. */
export function parseKb(raw: string, ceilingBytes: number): { bytes: number } | { error: string } {
  if (!/^\d{1,9}$/.test(raw.trim())) return { error: "size_invalid" };
  const bytes = Number(raw.trim()) * KB;
  if (bytes < KB) return { error: "size_invalid" };
  if (bytes > ceilingBytes) return { error: "size_too_large" };
  return { bytes };
}

function RuleCard({ rule }: { rule: UploadRule }) {
  const t = useTranslations("systemConfig");
  const canAdd = usePermission("file", "add");
  const save = useUpdateUploadRule();
  const reset = useResetUploadRule();
  const [selected, setSelected] = useState<string[]>(rule.extensions);
  const [size, setSize] = useState(bytesToKb(rule.max_bytes));
  const [confirmReset, setConfirmReset] = useState(false);
  useEffect(() => {
    setSelected(rule.extensions);
    setSize(bytesToKb(rule.max_bytes));
  }, [rule]);
  const parsed = parseKb(size, rule.ceiling_bytes);
  const sizeError = "error" in parsed ? parsed.error : null;
  const disabled = !canAdd || save.isPending;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {t(`category_${rule.category}`)}
          {rule.is_default ? <StatusBadge status="info" label={t("defaults")} /> : null}
        </CardTitle>
        <CardDescription>{t(`category_${rule.category}_hint`)}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">{t("allowed_types")}</legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {rule.available.map(({ extension, content_type }) => {
              const id = `${rule.category}-${extension}`;
              return (
                <label key={id} htmlFor={id} className="flex items-start gap-2 text-sm">
                  <Checkbox
                    id={id}
                    checked={selected.includes(extension)}
                    disabled={disabled}
                    onCheckedChange={(checked) =>
                      setSelected(
                        checked === true
                          ? [...selected, extension].sort()
                          : selected.filter((e) => e !== extension),
                      )
                    }
                  />
                  <span>
                    <span className="font-medium">.{extension}</span>
                    <span className="block text-xs text-muted-foreground" dir="ltr">
                      {content_type}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
        <div className="max-w-xs space-y-1">
          <Label htmlFor={`${rule.category}-size`}>{t("max_size_kb")}</Label>
          <Input
            id={`${rule.category}-size`}
            inputMode="numeric"
            dir="ltr"
            value={size}
            disabled={disabled}
            aria-invalid={sizeError !== null}
            onChange={(event) => setSize(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            {t("max_size_ceiling", { kb: bytesToKb(rule.ceiling_bytes) })}
          </p>
          {sizeError ? (
            <p role="alert" className="text-sm text-destructive">
              {t(sizeError, { kb: bytesToKb(rule.ceiling_bytes) })}
            </p>
          ) : null}
        </div>
        {selected.length === 0 ? (
          <p role="alert" className="text-sm text-destructive">
            {t("select_one_type")}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Can perm="file:add">
            <Button
              type="button"
              disabled={disabled || sizeError !== null || selected.length === 0}
              onClick={() =>
                "bytes" in parsed &&
                save.mutate(
                  {
                    category: rule.category,
                    body: { extensions: selected, max_bytes: parsed.bytes },
                  },
                  { onSuccess: () => toast.success(t("saved")) },
                )
              }
            >
              {save.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Save aria-hidden />
              )}
              {t("save")}
            </Button>
          </Can>
          {!rule.is_default ? (
            <Can perm="file:delete">
              <Button type="button" variant="outline" onClick={() => setConfirmReset(true)}>
                <RotateCcw aria-hidden />
                {t("reset_defaults")}
              </Button>
            </Can>
          ) : null}
        </div>
      </CardContent>
      <ConfirmDialog
        open={confirmReset}
        onOpenChange={setConfirmReset}
        title={t("reset_defaults_title")}
        description={t("reset_defaults_description")}
        confirmLabel={t("reset_defaults")}
        pending={reset.isPending}
        onConfirm={() =>
          reset.mutate(rule.category, {
            onSuccess: () => {
              toast.success(t("saved"));
              setConfirmReset(false);
            },
            onError: () => setConfirmReset(false),
          })
        }
      />
    </Card>
  );
}

export function UploadRulesPage() {
  const t = useTranslations("systemConfig");
  const query = useUploadRules();
  return (
    <RequirePermission perm="file:view">
      <PageHeader title={t("file_types_title")} description={t("file_types_description")} />
      {query.isPending ? (
        <Skeleton className="h-96 w-full" aria-busy />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="space-y-4">
          <Alert>
            <ShieldAlert aria-hidden />
            <AlertTitle>{t("never_allowed_title")}</AlertTitle>
            <AlertDescription>
              {t("never_allowed", {
                list: (query.data[0]?.forbidden_extensions ?? []).map((e) => `.${e}`).join(" "),
              })}
            </AlertDescription>
          </Alert>
          <div className="grid gap-4 xl:grid-cols-3">
            {query.data.map((rule) => (
              <RuleCard key={rule.category} rule={rule} />
            ))}
          </div>
        </div>
      )}
    </RequirePermission>
  );
}
