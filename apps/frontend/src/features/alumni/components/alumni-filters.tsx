"use client";

import { useTranslations } from "next-intl";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

import { useAlumniFilters } from "../api";
import type { AlumniStatus } from "../schemas";

export interface AlumniFilterValues {
  pass_out_year_id?: number;
  class_id?: number;
  status?: AlumniStatus;
}

const ALL = "all";

/** Pass-out year / class / status filters (options = years and classes that have alumni). */
export function AlumniFilterBar({
  value,
  onChange,
}: {
  value: AlumniFilterValues;
  onChange: (value: AlumniFilterValues) => void;
}) {
  const t = useTranslations("alumni");
  const filters = useAlumniFilters();
  const years = filters.data?.pass_out_years ?? [];
  const classes = filters.data?.classes ?? [];
  return (
    <div className="flex flex-wrap gap-2">
      <Select
        value={value.pass_out_year_id ? String(value.pass_out_year_id) : ALL}
        onValueChange={(v) =>
          onChange({ ...value, pass_out_year_id: v === ALL ? undefined : Number(v) })
        }
      >
        <SelectTrigger className="w-40" aria-label={t("pass_out_year")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{t("all_years")}</SelectItem>
          {years.map((y) => (
            <SelectItem key={y.id} value={String(y.id)}>
              {y.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={value.class_id ? String(value.class_id) : ALL}
        onValueChange={(v) => onChange({ ...value, class_id: v === ALL ? undefined : Number(v) })}
      >
        <SelectTrigger className="w-40" aria-label={t("class")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{t("all_classes")}</SelectItem>
          {classes.map((c) => (
            <SelectItem key={c.id} value={String(c.id)}>
              {c.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={value.status ?? ALL}
        onValueChange={(v) =>
          onChange({ ...value, status: v === ALL ? undefined : (v as AlumniStatus) })
        }
      >
        <SelectTrigger className="w-36" aria-label={t("status")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{t("all_statuses")}</SelectItem>
          <SelectItem value="alumni">{t("status_alumni")}</SelectItem>
          <SelectItem value="left">{t("status_left")}</SelectItem>
        </SelectContent>
      </Select>
    </div>
  );
}
