"use client";

import { Download, Save, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api, isApiError } from "@/lib/api-client";
import { usePermission } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamSubjects, useImportMarks, useMarksGrid, useSaveMarks } from "../api";
import {
  initialCells,
  isCellDirty,
  planSave,
  serverRowErrors,
  validateCell,
  type MarkCells,
} from "../marks-validation";
import type { Exam, ImportResult, MarkStatus, MarksGrid } from "../schemas";

export function MarksEntry({
  exam,
  classSectionId,
}: {
  exam: Exam;
  classSectionId: number | null;
}) {
  const t = useTranslations("exams");
  const papers = useExamSubjects(exam.id, classSectionId);
  const [paperId, setPaperId] = useState<number | null>(null);
  const grid = useMarksGrid(exam.id, paperId);

  useEffect(() => setPaperId(null), [classSectionId]);

  if (classSectionId === null) return <EmptyState title={t("pick_class_section")} />;
  return (
    <div className="flex flex-col gap-3 pt-2">
      <OptionSelect
        label={t("subject")}
        options={papers.data?.map((p) => ({
          id: p.id,
          label: `${p.subject_name ?? ""} (${p.max_marks})`,
        }))}
        value={paperId}
        onChange={setPaperId}
      />
      {paperId === null ? (
        <EmptyState title={t("pick_paper")} />
      ) : grid.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : grid.error ? (
        <ErrorState error={grid.error} onRetry={() => void grid.refetch()} />
      ) : grid.data.rows.length === 0 ? (
        <EmptyState title={t("no_exam_students")} description={t("assign_first")} />
      ) : (
        <MarksGridEditor key={`${paperId}-${grid.dataUpdatedAt}`} exam={exam} grid={grid.data} />
      )}
    </div>
  );
}

const STATUSES: MarkStatus[] = ["present", "absent", "exempt"];

function MarksGridEditor({ exam, grid }: { exam: Exam; grid: MarksGrid }) {
  const t = useTranslations("exams");
  const paper = grid.exam_subject;
  const maxMarks = Number(paper.max_marks);
  const save = useSaveMarks(exam.id, paper.id);
  const importer = useImportMarks(exam.id, paper.id);
  const canEdit = usePermission("exam_marks", "edit") && !grid.locked;
  const canImport = usePermission("marks_import", "add") && !grid.locked;
  const initial = useMemo(() => initialCells(grid.rows), [grid.rows]);
  const [cells, setCells] = useState<MarkCells>(initial);
  const [serverErrors, setServerErrors] = useState<Record<number, string>>({});
  const [preview, setPreview] = useState<{ file: File; result: ImportResult } | null>(null);
  const inputs = useRef<(HTMLInputElement | null)[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);

  const plan = planSave(grid.rows, initial, cells, maxMarks);
  const dirtyCount = plan.dirty.length;

  useEffect(() => {
    if (dirtyCount === 0) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirtyCount]);

  const setCell = (id: number, patch: Partial<MarkCells[number]>) => {
    setCells((c) => {
      const current = c[id];
      return current ? { ...c, [id]: { ...current, ...patch } } : c;
    });
    setServerErrors(({ [id]: _, ...rest }) => rest);
  };

  const onKey = (index: number) => (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" || event.key === "ArrowDown") {
      event.preventDefault();
      inputs.current[index + 1]?.focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      inputs.current[index - 1]?.focus();
    }
  };

  const onSave = () => {
    if (Object.keys(plan.errors).length > 0) {
      toast.error(t("fix_errors"));
      return;
    }
    if (plan.entries.length === 0) return;
    save.mutate(plan.entries, {
      onSuccess: (r) => toast.success(t("marks_saved", { count: r.saved })),
      onError: (error) => {
        if (isApiError(error)) {
          setServerErrors(serverRowErrors(error.details));
          toast.error(error.message);
        }
      },
    });
  };

  const downloadTemplate = async () => {
    try {
      await api.download(
        `/exams/${exam.id}/subjects/${paper.id}/marks/template`,
        `marks-${paper.subject_name ?? paper.id}.csv`,
      );
    } catch {
      toast.error(t("download_failed"));
    }
  };

  const pickFile = (file: File | undefined) => {
    if (!file) return;
    importer.mutate(
      { file, dryRun: true },
      { onSuccess: (result) => setPreview({ file, result }) },
    );
  };

  const confirmImport = () => {
    if (!preview) return;
    importer.mutate(
      { file: preview.file, dryRun: false },
      {
        onSuccess: (result) => {
          if (result.errors.length === 0) {
            toast.success(t("marks_imported", { count: result.saved }));
            setPreview(null);
          } else {
            setPreview({ file: preview.file, result });
          }
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted-foreground">
          {t("paper_info", { max: paper.max_marks, pass: paper.pass_marks })}
        </span>
        <div className="ms-auto flex flex-wrap items-center gap-2">
          {canImport ? (
            <>
              <Button variant="outline" size="sm" onClick={() => void downloadTemplate()}>
                <Download data-icon="inline-start" aria-hidden />
                {t("csv_template")}
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={importer.isPending}
                onClick={() => fileInput.current?.click()}
              >
                <Upload data-icon="inline-start" aria-hidden />
                {t("import_csv")}
              </Button>
              <input
                ref={fileInput}
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                aria-label={t("import_csv")}
                onChange={(e) => {
                  pickFile(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />
            </>
          ) : null}
          <span className="text-sm text-muted-foreground" aria-live="polite">
            {dirtyCount > 0 ? t("unsaved_count", { count: dirtyCount }) : t("no_changes")}
          </span>
          {canEdit ? (
            <Button onClick={onSave} disabled={dirtyCount === 0 || save.isPending}>
              <Save data-icon="inline-start" aria-hidden />
              {t("save_marks")}
            </Button>
          ) : null}
        </div>
      </div>
      {preview ? (
        <Alert variant={preview.result.errors.length ? "destructive" : "default"}>
          <AlertDescription className="flex flex-col gap-2">
            <span>
              {t("import_preview", {
                rows: preview.result.rows.length,
                errors: preview.result.errors.length,
              })}
            </span>
            {preview.result.errors.length > 0 ? (
              <ul className="list-disc ps-4">
                {preview.result.errors.map((e) => (
                  <li key={e.line}>{t("import_line", { line: e.line, message: e.message })}</li>
                ))}
              </ul>
            ) : null}
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={preview.result.errors.length > 0 || importer.isPending}
                onClick={confirmImport}
              >
                {t("confirm_import")}
              </Button>
              <Button size="sm" variant="outline" onClick={() => setPreview(null)}>
                {t("cancel")}
              </Button>
            </div>
          </AlertDescription>
        </Alert>
      ) : null}
      <div className="overflow-x-auto rounded-lg border">
        <Table aria-label={t("marks_grid_label", { subject: paper.subject_name ?? "" })}>
          <TableHeader>
            <TableRow>
              <TableHead className="w-16">{t("roll_no")}</TableHead>
              <TableHead>{t("student")}</TableHead>
              <TableHead className="w-36">{t("attendance")}</TableHead>
              <TableHead className="w-32">{t("marks_out_of", { max: paper.max_marks })}</TableHead>
              <TableHead>{t("note")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {grid.rows.map((row, index) => {
              const cell = cells[row.exam_student_id];
              if (!cell) return null;
              const dirty = isCellDirty(initial[row.exam_student_id], cell);
              const clientError = dirty ? validateCell(cell, maxMarks) : null;
              const error =
                serverErrors[row.exam_student_id] ??
                (clientError ? t(clientError, { max: paper.max_marks }) : null);
              const errorId = `mark-error-${row.exam_student_id}`;
              return (
                <TableRow key={row.exam_student_id} className={cn(dirty && "bg-amber-500/5")}>
                  <TableCell>{row.roll_no ?? "-"}</TableCell>
                  <TableCell>
                    <div className="font-medium">{row.full_name}</div>
                    <div className="text-xs text-muted-foreground">{row.admission_no}</div>
                  </TableCell>
                  <TableCell>
                    <Select
                      value={cell.status}
                      disabled={!canEdit}
                      onValueChange={(v) =>
                        setCell(row.exam_student_id, {
                          status: v as MarkStatus,
                          marks: v === "present" ? cell.marks : "",
                        })
                      }
                    >
                      <SelectTrigger
                        className="w-32"
                        aria-label={t("attendance_for", { name: row.full_name })}
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {STATUSES.map((s) => (
                          <SelectItem key={s} value={s}>
                            {t(`mark_${s}`)}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell>
                    <Input
                      ref={(el) => {
                        inputs.current[index] = el;
                      }}
                      inputMode="decimal"
                      className="w-24"
                      value={cell.marks}
                      disabled={!canEdit || cell.status !== "present"}
                      aria-label={t("marks_for", { name: row.full_name })}
                      aria-invalid={error ? true : undefined}
                      aria-describedby={error ? errorId : undefined}
                      onKeyDown={onKey(index)}
                      onChange={(e) => setCell(row.exam_student_id, { marks: e.target.value })}
                    />
                    {error ? (
                      <p id={errorId} className="mt-1 text-xs text-destructive">
                        {error}
                      </p>
                    ) : null}
                  </TableCell>
                  <TableCell>
                    <Input
                      maxLength={255}
                      value={cell.note}
                      disabled={!canEdit}
                      aria-label={t("note_for", { name: row.full_name })}
                      onChange={(e) => setCell(row.exam_student_id, { note: e.target.value })}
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
