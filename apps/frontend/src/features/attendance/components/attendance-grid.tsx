"use client";

import { Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { toast } from "sonner";

import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { cn } from "@/lib/utils";

import { useSaveSheet } from "../api";
import {
  buildPayload,
  dirtyIds,
  initialGrid,
  markAll,
  markableTypes,
  setRemark,
  setType,
  typeForKey,
  unmarkedIds,
  type GridState,
  type PeriodContext,
} from "../grid-state";
import type { AttendanceType, Sheet } from "../schemas";
import { OptionSelect } from "./option-select";

interface AttendanceGridProps {
  sheet: Sheet;
  types: readonly AttendanceType[];
  period: PeriodContext;
  canAdd: boolean;
  canEdit: boolean;
}

/** Keyboard-friendly marking grid. Letters/digits pick a type, arrows move between rows. */
export function AttendanceGrid({ sheet, types, period, canAdd, canEdit }: AttendanceGridProps) {
  const t = useTranslations("attendance");
  const save = useSaveSheet();
  const initial = useMemo(() => initialGrid(sheet.rows), [sheet.rows]);
  const [state, setState] = useState<GridState>(initial);
  const [bulkType, setBulkType] = useState<number | null>(null);
  const rowRefs = useRef<(HTMLDivElement | null)[]>([]);
  const markable = useMemo(() => markableTypes(types), [types]);
  const typeById = useMemo(() => new Map(types.map((type) => [type.id, type])), [types]);

  useEffect(() => setState(initial), [initial]);

  const dirty = dirtyIds(initial, state);
  const unmarked = unmarkedIds(state).length;
  const hasSaved = sheet.rows.some((r) => r.attendance_id !== null && r.source !== "auto_absent");
  const allowed = sheet.can_mark && (canAdd || (canEdit && hasSaved));

  useEffect(() => {
    if (dirty.length === 0) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty.length]);

  const onKey = (index: number, enrollmentId: number) => (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const next = index + (event.key === "ArrowDown" ? 1 : -1);
      rowRefs.current[next]?.focus();
      return;
    }
    if (!allowed || event.metaKey || event.ctrlKey || event.altKey) return;
    const type = typeForKey(types, event.key);
    if (type) {
      event.preventDefault();
      setState((s) => setType(s, enrollmentId, type.id));
      rowRefs.current[index + 1]?.focus();
    }
  };

  const onSave = () => {
    const payload = buildPayload(sheet, initial, state, period);
    if (!payload) return;
    save.mutate(payload, {
      onSuccess: (result) =>
        toast.success(t("saved", { created: result.created, updated: result.updated })),
    });
  };

  return (
    <div className="flex flex-col gap-3">
      {sheet.lock_reason ? (
        <Alert>
          <AlertDescription>
            {t(`lock_${sheet.lock_reason}`)}
            {sheet.holiday_name ? ` (${sheet.holiday_name})` : ""}
          </AlertDescription>
        </Alert>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <OptionSelect
          label={t("mark_all_type")}
          options={markable.map((type) => ({ id: type.id, label: type.name }))}
          value={bulkType}
          onChange={setBulkType}
          disabled={!allowed}
          className="sm:w-44"
        />
        <Button
          variant="outline"
          disabled={!allowed || bulkType === null}
          onClick={() => bulkType !== null && setState((s) => markAll(s, bulkType))}
        >
          {t("mark_all")}
        </Button>
        <Button
          variant="outline"
          disabled={!allowed || bulkType === null || unmarked === 0}
          onClick={() => bulkType !== null && setState((s) => markAll(s, bulkType, true))}
        >
          {t("mark_unmarked")}
        </Button>
        <div className="ms-auto flex items-center gap-3">
          <span className="text-sm text-muted-foreground" aria-live="polite">
            {dirty.length > 0 ? t("unsaved_count", { count: dirty.length }) : t("no_changes")}
            {unmarked > 0 ? ` · ${t("unmarked_count", { count: unmarked })}` : ""}
          </span>
          <Button onClick={onSave} disabled={!allowed || dirty.length === 0 || save.isPending}>
            <Save data-icon="inline-start" aria-hidden />
            {t("save")}
          </Button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        {t("keyboard_hint", {
          keys: markable.map((type, i) => `${i + 1}/${type.short_code} = ${type.name}`).join(", "),
        })}
      </p>
      <div className="rounded-lg border">
        <Table
          aria-label={t("sheet_label", { section: sheet.class_section_label, date: sheet.date })}
        >
          <TableHeader>
            <TableRow>
              <TableHead className="w-16">{t("roll_no")}</TableHead>
              <TableHead>{t("student")}</TableHead>
              <TableHead>{t("status")}</TableHead>
              <TableHead className="w-64">{t("remark")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sheet.rows.map((row, index) => {
              const entry = state[row.enrollment_id];
              const isDirty = dirty.includes(row.enrollment_id);
              return (
                <TableRow key={row.enrollment_id} className={cn(isDirty && "bg-amber-500/5")}>
                  <TableCell>{row.roll_no ?? "-"}</TableCell>
                  <TableCell>
                    <div className="font-medium">{row.full_name}</div>
                    <div className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
                      {row.admission_no}
                      {row.on_leave ? <Badge variant="secondary">{t("on_leave")}</Badge> : null}
                      {row.source && row.source !== "manual" ? (
                        <Badge variant="outline">{t(`source_${row.source}`)}</Badge>
                      ) : null}
                      {row.in_time ? (
                        <span>
                          {t("in_out", {
                            in: row.in_time.slice(0, 5),
                            out: row.out_time?.slice(0, 5) ?? "-",
                          })}
                        </span>
                      ) : null}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div
                      ref={(el) => {
                        rowRefs.current[index] = el;
                      }}
                      role="radiogroup"
                      aria-label={t("status_for", { name: row.full_name })}
                      tabIndex={0}
                      onKeyDown={onKey(index, row.enrollment_id)}
                      className="flex flex-wrap gap-1 rounded-md p-0.5 outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {markable.map((type) => {
                        const selected = entry?.typeId === type.id;
                        return (
                          <Button
                            key={type.id}
                            type="button"
                            size="sm"
                            tabIndex={-1}
                            role="radio"
                            aria-checked={selected}
                            title={type.name}
                            variant={selected ? "default" : "outline"}
                            disabled={!allowed}
                            onClick={() => setState((s) => setType(s, row.enrollment_id, type.id))}
                          >
                            {type.short_code}
                          </Button>
                        );
                      })}
                      {entry?.typeId && !markable.some((type) => type.id === entry.typeId) ? (
                        <StatusBadge
                          status="other"
                          label={typeById.get(entry.typeId)?.name ?? "?"}
                        />
                      ) : null}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Input
                      aria-label={t("remark_for", { name: row.full_name })}
                      value={entry?.remark ?? ""}
                      maxLength={255}
                      disabled={!allowed}
                      onChange={(e) =>
                        setState((s) => setRemark(s, row.enrollment_id, e.target.value))
                      }
                    />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
