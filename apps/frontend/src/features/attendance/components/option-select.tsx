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

export interface IdOption {
  id: number;
  label: string;
}

interface OptionSelectProps {
  options: readonly IdOption[] | undefined;
  value: number | null;
  onChange: (value: number | null) => void;
  label: string;
  placeholder?: string;
  /** Adds an "all / none" entry that maps to null. */
  allowEmpty?: boolean;
  emptyLabel?: string;
  disabled?: boolean;
  className?: string;
}

const EMPTY = "__none__";

/** Select over `{id, label}` options with a numeric value (class-sections, exams, ...). */
export function OptionSelect({
  options,
  value,
  onChange,
  label,
  placeholder,
  allowEmpty = false,
  emptyLabel,
  disabled,
  className,
}: OptionSelectProps) {
  const t = useTranslations("attendance");
  return (
    <Select
      value={value === null ? (allowEmpty ? EMPTY : "") : String(value)}
      onValueChange={(raw) => onChange(raw === EMPTY || raw === "" ? null : Number(raw))}
      disabled={disabled || !options}
    >
      <SelectTrigger className={cn("w-full sm:w-56", className)} aria-label={label}>
        <SelectValue placeholder={placeholder ?? label} />
      </SelectTrigger>
      <SelectContent>
        {allowEmpty ? <SelectItem value={EMPTY}>{emptyLabel ?? t("all")}</SelectItem> : null}
        {(options ?? []).map((option) => (
          <SelectItem key={option.id} value={String(option.id)}>
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
