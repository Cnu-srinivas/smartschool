"use client";

import { useTranslations } from "next-intl";
import { useWatch, type Control } from "react-hook-form";

import { MoneyField, NumberField, SelectField, TextField } from "@/components/form";
import { StatusBadge } from "@/components/status-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useAllClassSections } from "@/features/academics/api";
import type { FineRuleFormValues } from "@/features/fees/schemas";
import { cn } from "@/lib/utils";

import { useRouteOptions } from "../api";
import type { AssignmentStatus, FeeLineStatus, TransportSyncResult } from "../schemas";

const ALL = "__all__";

export interface FilterOption {
  value: string;
  label: string;
}

/** Toolbar select with an "All" entry; emits undefined for "All". */
export function FilterSelect({
  value,
  onChange,
  options,
  label,
  allLabel,
  className,
}: {
  value: string | undefined;
  onChange: (value: string | undefined) => void;
  options: readonly FilterOption[];
  label: string;
  allLabel: string;
  className?: string;
}) {
  return (
    <Select value={value ?? ALL} onValueChange={(v) => onChange(v === ALL ? undefined : v)}>
      <SelectTrigger className={cn("w-full sm:w-48", className)} aria-label={label}>
        <SelectValue placeholder={label} />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function ClassSectionFilter({
  value,
  onChange,
}: {
  value: number | undefined;
  onChange: (value: number | undefined) => void;
}) {
  const t = useTranslations("transport");
  const { data } = useAllClassSections();
  return (
    <FilterSelect
      label={t("class_section")}
      allLabel={t("all_classes")}
      value={value ? String(value) : undefined}
      onChange={(v) => onChange(v ? Number(v) : undefined)}
      options={(data ?? []).map((cs) => ({ value: String(cs.id), label: cs.label }))}
    />
  );
}

export function RouteFilter({
  value,
  onChange,
}: {
  value: number | undefined;
  onChange: (value: number | undefined) => void;
}) {
  const t = useTranslations("transport");
  const { data } = useRouteOptions();
  return (
    <FilterSelect
      label={t("route")}
      allLabel={t("all_routes")}
      value={value ? String(value) : undefined}
      onChange={(v) => onChange(v ? Number(v) : undefined)}
      options={(data?.items ?? []).map((r) => ({ value: String(r.id), label: r.title }))}
    />
  );
}

const ASSIGNMENT_TONES = { active: "success", changed: "info", cancelled: "neutral" } as const;

export function AssignmentStatusBadge({ status }: { status: AssignmentStatus }) {
  const t = useTranslations("transport");
  return (
    <StatusBadge
      status={status}
      label={t(`assignment_status.${status}`)}
      tone={ASSIGNMENT_TONES[status]}
    />
  );
}

export function FeeLineStatusBadge({ status }: { status: FeeLineStatus }) {
  const t = useTranslations("transport");
  return (
    <StatusBadge
      status={status === "void" ? "cancelled" : status}
      label={t(`line_status.${status}`)}
    />
  );
}

/** "07:10:00" → "07:10" (LTR). */
export function TimeText({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="text-muted-foreground">—</span>;
  return (
    <span dir="ltr" className="tabular-nums">
      {value.slice(0, 5)}
    </span>
  );
}

/** A form that holds one fine rule under the `fine` key (fees FineRule form shape). */
export interface FineHost {
  fine: FineRuleFormValues;
}

/** Fine rule inputs (reuses the fees fine-rule shape: none / fixed / percentage / per day). */
export function FineRuleFields({ control }: { control: Control<FineHost> }) {
  const t = useTranslations("transport");
  const kind = useWatch({ control, name: "fine.kind" });
  return (
    <div className="grid gap-3 sm:grid-cols-4">
      <SelectField
        control={control}
        name="fine.kind"
        label={t("fine.rule")}
        options={(["none", "fixed", "percentage", "per_day"] as const).map((k) => ({
          value: k,
          label: t(`fine.${k}`),
        }))}
      />
      {kind === "fixed" || kind === "per_day" ? (
        <MoneyField
          control={control}
          name="fine.amount"
          label={kind === "per_day" ? t("fine.per_day_amount") : t("fine.amount")}
          required
        />
      ) : null}
      {kind === "percentage" ? (
        <TextField
          control={control}
          name="fine.percent"
          label={t("fine.percent")}
          inputMode="decimal"
          dir="ltr"
          required
        />
      ) : null}
      {kind === "per_day" ? (
        <MoneyField control={control} name="fine.cap" label={t("fine.cap")} />
      ) : null}
      {kind !== "none" ? (
        <NumberField
          control={control}
          name="fine.grace_days"
          label={t("fine.grace_days")}
          min={0}
          max={365}
        />
      ) : null}
    </div>
  );
}

/** "2 students: 3 created, 1 updated, 0 removed, 0 kept (paid)". */
export function useSyncSummary() {
  const t = useTranslations("transport");
  return (result: TransportSyncResult) =>
    t("sync_summary", {
      students: result.students,
      created: result.created,
      updated: result.updated,
      removed: result.removed,
      kept: result.kept_locked,
    });
}
