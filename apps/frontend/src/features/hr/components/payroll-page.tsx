"use client";

import { CheckCircle2, Calculator, PlayCircle } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { type ReactNode, useEffect, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useHeads } from "@/features/finance/api";
import { Can, usePermission } from "@/lib/permissions";

import {
  hrApi,
  useHrSettings,
  useMasterOptions,
  usePayrollMutation,
  useUpdateHrSettings,
} from "../api";
import type { PayrollGenerateResult, PayrollPreview } from "../schemas";
import { MonthPicker, currentYearMonth, useMonthName } from "./month-picker";
import { PayrollPreviewTable, isSelectable } from "./payroll-preview-table";
import { PayslipsTable } from "./payslip-components";

const ALL = "all";

export function PayrollPage() {
  const t = useTranslations("hr");
  return (
    <RequirePermission perm="staff_payroll:view">
      <PageHeader title={t("payroll")} description={t("payroll_description")} />
      <Tabs defaultValue="run" className="space-y-4">
        <TabsList>
          <TabsTrigger value="run">{t("payroll_run")}</TabsTrigger>
          <TabsTrigger value="payslips">{t("payslips")}</TabsTrigger>
          <Can perm="general_setting:edit">
            <TabsTrigger value="settings">{t("hr_settings")}</TabsTrigger>
          </Can>
        </TabsList>
        <TabsContent value="run">
          <PayrollWizard />
        </TabsContent>
        <TabsContent value="payslips">
          <PayslipsTab />
        </TabsContent>
        <TabsContent value="settings">
          <HrSettingsForm />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function Step({
  n,
  title,
  done,
  children,
}: {
  n: number;
  title: string;
  done?: boolean;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <span className="flex size-6 items-center justify-center rounded-full bg-muted text-xs">
            {done ? <CheckCircle2 className="size-4 text-emerald-600" aria-hidden /> : n}
          </span>
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">{children}</CardContent>
    </Card>
  );
}

/** select month -> preview (server-computed) -> generate drafts -> finalize -> pay (per payslip). */
function PayrollWizard() {
  const t = useTranslations("hr");
  const monthName = useMonthName();
  const departments = useMasterOptions("departments");
  const canGenerate = usePermission("staff_payroll", "add");
  const canFinalize = usePermission("staff_payroll", "edit");
  const [period, setPeriod] = useState<{ year: number; month: number | null }>(currentYearMonth());
  const [department, setDepartment] = useState(ALL);
  const [preview, setPreview] = useState<PayrollPreview | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [regenerate, setRegenerate] = useState(false);
  const [result, setResult] = useState<PayrollGenerateResult | null>(null);
  const month = period.month ?? 1;

  const previewMutation = usePayrollMutation(hrApi.preview);
  const generate = usePayrollMutation(hrApi.generate);
  const finalize = usePayrollMutation(hrApi.bulkFinalize);

  const runPreview = () =>
    previewMutation.mutate(
      {
        year: period.year,
        month,
        department_id: department === ALL ? undefined : Number(department),
      },
      {
        onSuccess: (data) => {
          setPreview(data);
          setResult(null);
          setSelected(
            new Set(data.items.filter((i) => isSelectable(i, regenerate)).map((i) => i.staff_id)),
          );
        },
      },
    );

  useEffect(() => {
    setPreview(null);
    setResult(null);
  }, [period.year, period.month, department]);

  const periodLabel = `${monthName(month)} ${period.year}`;
  const draftIds = result ? [...result.created, ...result.regenerated] : [];

  return (
    <div className="space-y-4">
      <Step n={1} title={t("step_select_month")} done={preview !== null}>
        <div className="flex flex-wrap items-end gap-3">
          <MonthPicker value={period} onChange={setPeriod} />
          <Select value={department} onValueChange={setDepartment}>
            <SelectTrigger className="w-full sm:w-48" aria-label={t("department")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>{t("all_departments")}</SelectItem>
              {(departments.data ?? []).map((d) => (
                <SelectItem key={d.id} value={String(d.id)}>
                  {d.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button onClick={runPreview} disabled={previewMutation.isPending}>
            <Calculator className="size-4" aria-hidden />
            {t("preview_payroll")}
          </Button>
        </div>
      </Step>

      {previewMutation.isPending ? <Skeleton className="h-48 w-full" /> : null}
      {previewMutation.error && !preview ? (
        <ErrorState error={previewMutation.error} onRetry={runPreview} />
      ) : null}

      {preview ? (
        <Step n={2} title={t("step_review", { period: periodLabel })} done={result !== null}>
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-2">
              <Switch
                id="regen"
                checked={regenerate}
                onCheckedChange={(v) => {
                  setRegenerate(v);
                  setSelected(
                    new Set(preview.items.filter((i) => isSelectable(i, v)).map((i) => i.staff_id)),
                  );
                }}
              />
              <Label htmlFor="regen">{t("regenerate_drafts")}</Label>
            </div>
            <span className="text-sm text-muted-foreground">
              {t("selected_count", { count: selected.size })}
            </span>
            {canGenerate ? (
              <Button
                className="ms-auto"
                disabled={selected.size === 0 || generate.isPending}
                onClick={() =>
                  generate.mutate(
                    {
                      year: period.year,
                      month,
                      staff_ids: [...selected],
                      regenerate_drafts: regenerate,
                    },
                    {
                      onSuccess: (res) => {
                        setResult(res);
                        toast.success(
                          t("payslips_generated", {
                            count: res.created.length + res.regenerated.length,
                          }),
                        );
                        runPreview();
                      },
                    },
                  )
                }
              >
                <PlayCircle className="size-4" aria-hidden />
                {t("generate_payslips")}
              </Button>
            ) : null}
          </div>
          <PayrollPreviewTable
            preview={preview}
            selected={selected}
            onSelectedChange={setSelected}
            regenerateDrafts={regenerate}
          />
        </Step>
      ) : null}

      {result ? (
        <Step n={3} title={t("step_finalize")}>
          <Alert>
            <AlertTitle>{t("generation_result")}</AlertTitle>
            <AlertDescription>
              {t("generation_summary", {
                created: result.created.length,
                regenerated: result.regenerated.length,
                skipped: result.skipped.length,
              })}
              {result.skipped.length ? (
                <ul className="mt-2 list-disc ps-5">
                  {result.skipped.map((s) => (
                    <li key={`${s.staff_id}-${s.reason}`}>
                      {preview?.items.find((i) => i.staff_id === s.staff_id)?.staff_name ??
                        `#${s.staff_id}`}
                      : {t(`skip_${s.reason}`)}
                    </li>
                  ))}
                </ul>
              ) : null}
            </AlertDescription>
          </Alert>
          {canFinalize && draftIds.length ? (
            <Button
              disabled={finalize.isPending}
              onClick={() =>
                finalize.mutate(draftIds, {
                  onSuccess: (res) =>
                    toast.success(t("payslips_finalized", { count: res.done.length })),
                })
              }
            >
              <CheckCircle2 className="size-4" aria-hidden />
              {t("finalize_generated")}
            </Button>
          ) : null}
          <p className="text-sm text-muted-foreground">{t("step_pay_hint")}</p>
          <PayslipsTable filters={{ year: period.year, month }} />
        </Step>
      ) : null}
    </div>
  );
}

function PayslipsTab() {
  const t = useTranslations("hr");
  const [period, setPeriod] = useState<{ year: number; month: number | null }>(currentYearMonth());
  const [status, setStatus] = useState<string>(ALL);
  return (
    <PayslipsTable
      filters={{
        year: period.year,
        month: period.month ?? undefined,
        status: status === ALL ? undefined : (status as "draft" | "finalized" | "paid"),
      }}
      toolbar={
        <>
          <MonthPicker value={period} onChange={setPeriod} allowAllMonths />
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger className="w-full sm:w-36" aria-label={t("status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>{t("all_statuses")}</SelectItem>
              {(["draft", "finalized", "paid"] as const).map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`payslip_${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </>
      }
    />
  );
}

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6];
const DEFAULT_HEAD = "default";

function HrSettingsForm() {
  const t = useTranslations("hr");
  const locale = useLocale();
  const query = useHrSettings();
  const update = useUpdateHrSettings();
  const [weekend, setWeekend] = useState<number[]>([]);
  const [tax, setTax] = useState("0");
  const [prefix, setPrefix] = useState("");
  const [email, setEmail] = useState("");
  const [expenseHead, setExpenseHead] = useState(DEFAULT_HEAD);
  // Listing expense heads needs a finance permission; without it the select is hidden.
  const heads = useHeads("expense", { size: 100, is_active: true });
  useEffect(() => {
    if (query.data) {
      setExpenseHead(
        query.data.salary_expense_head_id === null
          ? DEFAULT_HEAD
          : String(query.data.salary_expense_head_id),
      );
      setWeekend(query.data.weekend_days);
      setTax(query.data.payroll_tax_percent);
      setPrefix(query.data.employee_id_prefix);
      setEmail(query.data.leave_notification_email ?? "");
    }
  }, [query.data]);
  const dayName = (d: number) =>
    new Intl.DateTimeFormat(locale, { weekday: "long", timeZone: "UTC" }).format(
      new Date(Date.UTC(2024, 0, 1 + d)),
    );

  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <Card>
      <CardContent className="space-y-4 pt-6">
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">{t("weekend_days")}</legend>
          <div className="flex flex-wrap gap-4">
            {WEEKDAYS.map((d) => (
              <div key={d} className="flex items-center gap-2">
                <Checkbox
                  id={`wd-${d}`}
                  checked={weekend.includes(d)}
                  onCheckedChange={(v) =>
                    setWeekend((w) => (v === true ? [...w, d] : w.filter((x) => x !== d)))
                  }
                />
                <Label htmlFor={`wd-${d}`}>{dayName(d)}</Label>
              </div>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{t("weekend_days_hint")}</p>
        </fieldset>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="space-y-1">
            <Label htmlFor="tax">{t("payroll_tax_percent")}</Label>
            <Input
              id="tax"
              inputMode="decimal"
              value={tax}
              onChange={(e) =>
                /^\d{0,3}(\.\d{0,2})?$/.test(e.target.value) && setTax(e.target.value)
              }
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="prefix">{t("employee_id_prefix")}</Label>
            <Input
              id="prefix"
              maxLength={20}
              value={prefix}
              onChange={(e) => setPrefix(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="notify">{t("leave_notification_email")}</Label>
            <Input
              id="notify"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          {heads.data ? (
            <div className="space-y-1">
              <Label htmlFor="salary-head">{t("salary_expense_head")}</Label>
              <Select value={expenseHead} onValueChange={setExpenseHead}>
                <SelectTrigger id="salary-head" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={DEFAULT_HEAD}>{t("salary_expense_head_default")}</SelectItem>
                  {heads.data.items.map((h) => (
                    <SelectItem key={h.id} value={String(h.id)}>
                      {h.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">{t("salary_expense_head_hint")}</p>
            </div>
          ) : null}
        </div>
        <Button
          disabled={update.isPending}
          onClick={() =>
            update.mutate(
              {
                weekend_days: weekend,
                payroll_tax_percent: tax || "0",
                employee_id_prefix: prefix,
                leave_notification_email: email || null,
                ...(heads.data
                  ? {
                      salary_expense_head_id:
                        expenseHead === DEFAULT_HEAD ? null : Number(expenseHead),
                    }
                  : {}),
              },
              { onSuccess: () => toast.success(t("saved")) },
            )
          }
        >
          {t("save")}
        </Button>
      </CardContent>
    </Card>
  );
}
