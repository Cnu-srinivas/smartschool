"use client";

import { useTranslations } from "next-intl";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";

import { useClassSectionOptions } from "../api";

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
  allLabel?: string;
  className?: string;
}) {
  const t = useTranslations("fees");
  return (
    <Select value={value ?? ALL} onValueChange={(v) => onChange(v === ALL ? undefined : v)}>
      <SelectTrigger className={cn("w-44", className)} aria-label={label}>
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

/** Class-section filter backed by GET /class-sections. */
export function ClassSectionFilter({
  value,
  onChange,
  className,
}: {
  value: number | undefined;
  onChange: (value: number | undefined) => void;
  className?: string;
}) {
  const t = useTranslations("fees");
  const { data } = useClassSectionOptions();
  return (
    <FilterSelect
      className={className}
      label={t("class_section")}
      allLabel={t("all_classes")}
      value={value ? String(value) : undefined}
      onChange={(v) => onChange(v ? Number(v) : undefined)}
      options={(data ?? []).map((cs) => ({ value: String(cs.id), label: cs.label }))}
    />
  );
}
