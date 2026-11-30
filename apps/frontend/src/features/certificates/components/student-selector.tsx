"use client";

import { Search, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { useStudentOptions } from "../api";
import type { StudentOption } from "../schemas";

export const MAX_SELECTION = 200;

interface SelectionTableProps<T extends { id: number }> {
  rows: T[];
  selected: number[];
  onChange: (ids: number[]) => void;
  label: string;
  columns: { header: string; cell: (row: T) => ReactNode }[];
}

/** Checkbox table shared by the student and staff selectors. */
export function SelectionTable<T extends { id: number }>({
  rows,
  selected,
  onChange,
  label,
  columns,
}: SelectionTableProps<T>) {
  const t = useTranslations("certificates");
  const chosen = new Set(selected);
  const allOnPage = rows.length > 0 && rows.every((r) => chosen.has(r.id));
  const toggleAll = (on: boolean) => {
    const next = new Set(chosen);
    for (const row of rows) {
      if (on) next.add(row.id);
      else next.delete(row.id);
    }
    onChange([...next].slice(0, MAX_SELECTION));
  };
  const toggle = (id: number, on: boolean) => {
    const next = new Set(chosen);
    if (on) next.add(id);
    else next.delete(id);
    onChange([...next].slice(0, MAX_SELECTION));
  };
  return (
    <div className="max-h-[28rem] overflow-y-auto rounded-md border">
      <Table aria-label={label}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-10">
              <Checkbox
                aria-label={t("select_all")}
                checked={allOnPage}
                onCheckedChange={(v) => toggleAll(v === true)}
              />
            </TableHead>
            {columns.map((c) => (
              <TableHead key={c.header}>{c.header}</TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.id} data-state={chosen.has(row.id) ? "selected" : undefined}>
              <TableCell>
                <Checkbox
                  aria-label={t("select_row", { id: row.id })}
                  checked={chosen.has(row.id)}
                  onCheckedChange={(v) => toggle(row.id, v === true)}
                />
              </TableCell>
              {columns.map((c) => (
                <TableCell key={c.header}>{c.cell(row)}</TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

export function SelectionSummary({ count, onClear }: { count: number; onClear: () => void }) {
  const t = useTranslations("certificates");
  return (
    <div className="flex items-center gap-3 text-sm">
      <span>{t("selected_count", { count })}</span>
      {count > 0 ? (
        <Button type="button" variant="ghost" size="sm" onClick={onClear}>
          {t("clear_selection")}
        </Button>
      ) : null}
    </div>
  );
}

/** Pick students of the selected academic year by class-section and/or search. */
export function StudentSelector({
  selected,
  onChange,
}: {
  selected: number[];
  onChange: (ids: number[]) => void;
}) {
  const t = useTranslations("certificates");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const enabled = classSectionId !== null || q.length > 0;
  const query = useStudentOptions(
    {
      class_section_id: classSectionId ?? undefined,
      q: q || undefined,
      size: MAX_SELECTION,
      sort: classSectionId ? "roll_no" : "name",
    },
    enabled,
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="sm:w-64">
          <ClassSectionPicker
            value={classSectionId}
            onChange={setClassSectionId}
            aria-label={t("class_section")}
          />
        </div>
        <InputGroup className="sm:w-72">
          <InputGroupAddon>
            <Search aria-hidden />
          </InputGroupAddon>
          <InputGroupInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("search_students")}
            aria-label={t("search_students")}
          />
        </InputGroup>
      </div>
      <SelectionSummary count={selected.length} onClear={() => onChange([])} />
      {!enabled ? (
        <EmptyState icon={Users} title={t("pick_students_hint")} />
      ) : query.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState title={t("no_students")} />
      ) : (
        <SelectionTable<StudentOption>
          rows={query.data.items}
          selected={selected}
          onChange={onChange}
          label={t("students")}
          columns={[
            { header: t("admission_no"), cell: (s) => s.admission_no },
            {
              header: t("student"),
              cell: (s) => (
                <span className="flex items-center gap-2">
                  {s.full_name}
                  {s.enrollment_status === "left" || s.enrollment_status === "alumni" ? (
                    <StatusBadge
                      status={s.enrollment_status}
                      label={t(`enrollment_${s.enrollment_status}`)}
                      tone="neutral"
                    />
                  ) : null}
                </span>
              ),
            },
            { header: t("roll_no"), cell: (s) => s.roll_no ?? "-" },
            { header: t("class_section"), cell: (s) => s.class_section_label },
          ]}
        />
      )}
    </div>
  );
}
