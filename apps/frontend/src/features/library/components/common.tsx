"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";

import { StatusBadge } from "@/components/status-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import { cn } from "@/lib/utils";

import type { CopyStatus, FineStatus, LoanStatus, MemberType } from "../schemas";
import { loanDisplayStatus } from "../schemas";

const ALL = "__all__";

export interface FilterOption {
  value: string;
  label: string;
}

/** Toolbar select with an "All" entry; emits `undefined` for "All". */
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
  allLabel?: string;
  className?: string;
}) {
  const t = useTranslations("library");
  return (
    <Select value={value ?? ALL} onValueChange={(v) => onChange(v === ALL ? undefined : v)}>
      <SelectTrigger className={cn("w-full sm:w-44", className)} aria-label={label}>
        <SelectValue placeholder={label} />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel ?? t("all")}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

interface ClassSectionOption {
  id: number;
  label: string;
}

/** Class-section filter backed by GET /class-sections (any staff user). */
export function ClassSectionFilter({
  value,
  onChange,
  className,
}: {
  value: number | undefined;
  onChange: (value: number | undefined) => void;
  className?: string;
}) {
  const t = useTranslations("library");
  const { data } = useQuery({
    queryKey: ["library", "class-sections"],
    queryFn: () =>
      api.get<Page<ClassSectionOption>>("/class-sections", {
        query: { size: 200, is_active: true },
      }),
    staleTime: 5 * 60_000,
  });
  return (
    <FilterSelect
      className={className}
      label={t("class_section")}
      allLabel={t("all_classes")}
      value={value ? String(value) : undefined}
      onChange={(v) => onChange(v ? Number(v) : undefined)}
      options={(data?.items ?? []).map((cs) => ({ value: String(cs.id), label: cs.label }))}
    />
  );
}

export function MemberTypeFilter({
  value,
  onChange,
}: {
  value: MemberType | undefined;
  onChange: (value: MemberType | undefined) => void;
}) {
  const t = useTranslations("library");
  return (
    <FilterSelect
      label={t("member_type")}
      allLabel={t("all_members")}
      value={value}
      onChange={(v) => onChange(v as MemberType | undefined)}
      options={[
        { value: "student", label: t("member_types.student") },
        { value: "staff", label: t("member_types.staff") },
      ]}
    />
  );
}

const COPY_TONES: Record<CopyStatus, "success" | "info" | "danger" | "warning" | "neutral"> = {
  available: "success",
  issued: "info",
  lost: "danger",
  damaged: "warning",
  withdrawn: "neutral",
};

export function CopyStatusBadge({ status }: { status: CopyStatus }) {
  const t = useTranslations("library.copy_status");
  return <StatusBadge status={status} label={t(status)} tone={COPY_TONES[status]} />;
}

export function LoanStatusBadge({ loan }: { loan: { status: LoanStatus; days_overdue: number } }) {
  const t = useTranslations("library.loan_status");
  const status = loanDisplayStatus(loan);
  const tone =
    status === "overdue"
      ? "danger"
      : status === "issued"
        ? "info"
        : status === "lost"
          ? "danger"
          : "success";
  return <StatusBadge status={status} label={t(status as never)} tone={tone} />;
}

export function FineStatusBadge({ status }: { status: FineStatus }) {
  const t = useTranslations("library.fine_status");
  const tone = status === "unpaid" ? "danger" : status === "paid" ? "success" : "neutral";
  return <StatusBadge status={status} label={t(status)} tone={tone} />;
}
