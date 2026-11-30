"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Download, FileUp, Loader2, Lock, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { isApiError } from "@/lib/api-client";
import { Can, usePermission } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { onlineExamsApi, useOnlineExamLookups, useQuestionMutations, useQuestions } from "../api";
import {
  QUESTION_LEVELS,
  QUESTION_TYPES,
  type Question,
  type QuestionImportReport,
  type QuestionLevel,
  type QuestionType,
} from "../schemas";
import { QuestionFormSheet } from "./question-form-sheet";
import { SanitizedHtml } from "./shared";

export function QuestionBankPage() {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const lookups = useOnlineExamLookups();
  const [subjectId, setSubjectId] = useState<number | null>(null);
  const [classId, setClassId] = useState<number | null>(null);
  const [type, setType] = useState<QuestionType | null>(null);
  const [level, setLevel] = useState<QuestionLevel | null>(null);
  const query = useQuestions({
    ...table.params,
    subject_id: subjectId ?? undefined,
    class_id: classId ?? undefined,
    question_type: type ?? undefined,
    level: level ?? undefined,
  });
  const { remove } = useQuestionMutations();
  const canEdit = usePermission("question_bank", "edit");
  const canDelete = usePermission("question_bank", "delete");
  const [editing, setEditing] = useState<Question | "new" | null>(null);
  const [deleting, setDeleting] = useState<Question | null>(null);
  const [importing, setImporting] = useState(false);

  const columns = useMemo<ColumnDef<Question>[]>(
    () => [
      {
        id: "question",
        header: t("question"),
        enableHiding: false,
        meta: { csv: (row) => row.question_html.replace(/<[^>]+>/g, " ").trim() },
        cell: ({ row }) => (
          <div className="max-w-xl space-y-1">
            <SanitizedHtml html={row.original.question_html} className="line-clamp-3" />
            {row.original.is_locked ? (
              <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                <Lock className="size-3" aria-hidden />
                {t("locked")}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "question_type",
        header: t("question_type"),
        enableSorting: true,
        meta: { csv: (row) => t(`type.${row.question_type}`) },
        cell: ({ row }) => (
          <Badge variant="outline">{t(`type.${row.original.question_type}`)}</Badge>
        ),
      },
      {
        accessorKey: "level",
        header: t("level"),
        enableSorting: true,
        meta: { csv: (row) => t(`level_${row.level}`) },
        cell: ({ row }) => t(`level_${row.original.level}`),
      },
      { accessorKey: "subject_name", header: t("subject") },
      {
        accessorKey: "class_name",
        header: t("class"),
        cell: ({ row }) => row.original.class_name ?? t("any_class"),
      },
      { accessorKey: "exam_count", header: t("used_in_exams") },
    ],
    [t],
  );

  return (
    <RequirePermission perm="question_bank:view">
      <PageHeader
        title={t("question_bank")}
        description={t("question_bank_description")}
        actions={
          <>
            <Can perm="question_import:view">
              <Button variant="outline" onClick={() => setImporting(true)}>
                <FileUp data-icon="inline-start" aria-hidden />
                {t("import_questions")}
              </Button>
            </Can>
            <Can perm="question_bank:add">
              <Button onClick={() => setEditing("new")}>
                <Plus data-icon="inline-start" aria-hidden />
                {t("add_question")}
              </Button>
            </Can>
          </>
        }
      />
      <DataTable
        label={t("question_bank")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="question-bank"
        searchPlaceholder={t("search_questions")}
        toolbar={
          <div className="flex flex-wrap gap-2">
            <OptionSelect
              label={t("subject")}
              allowEmpty
              emptyLabel={t("all_subjects")}
              options={lookups.data?.subjects.map((s) => ({ id: s.id, label: s.name }))}
              value={subjectId}
              onChange={(v) => {
                setSubjectId(v);
                table.resetPage();
              }}
            />
            <OptionSelect
              label={t("class")}
              allowEmpty
              emptyLabel={t("all_classes")}
              options={lookups.data?.classes.map((c) => ({ id: c.id, label: c.name }))}
              value={classId}
              onChange={(v) => {
                setClassId(v);
                table.resetPage();
              }}
            />
            <OptionSelect
              label={t("question_type")}
              className="sm:w-44"
              allowEmpty
              emptyLabel={t("all_types")}
              options={QUESTION_TYPES.map((v, i) => ({ id: i, label: t(`type.${v}`) }))}
              value={type === null ? null : QUESTION_TYPES.indexOf(type)}
              onChange={(v) => {
                setType(v === null ? null : (QUESTION_TYPES[v] ?? null));
                table.resetPage();
              }}
            />
            <OptionSelect
              label={t("level")}
              className="sm:w-36"
              allowEmpty
              emptyLabel={t("all_levels")}
              options={QUESTION_LEVELS.map((v, i) => ({ id: i, label: t(`level_${v}`) }))}
              value={level === null ? null : QUESTION_LEVELS.indexOf(level)}
              onChange={(v) => {
                setLevel(v === null ? null : (QUESTION_LEVELS[v] ?? null));
                table.resetPage();
              }}
            />
          </div>
        }
        rowActions={(q) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => setEditing(q),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                disabled: q.exam_count > 0,
                onSelect: () => setDeleting(q),
              },
            ]}
          />
        )}
      />
      <QuestionFormSheet
        question={editing}
        defaults={{ subject_id: subjectId, class_id: classId }}
        onClose={() => setEditing(null)}
      />
      <QuestionImportDialog open={importing} onClose={() => setImporting(false)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_question_title")}
          description={t("delete_question_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("question_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

export function QuestionImportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const lookups = useOnlineExamLookups();
  const { importCsv } = useQuestionMutations();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [subjectId, setSubjectId] = useState<number | null>(null);
  const [classId, setClassId] = useState<number | null>(null);
  const [report, setReport] = useState<QuestionImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canImport = usePermission("question_import", "add");

  const reset = () => {
    setFile(null);
    setReport(null);
    setError(null);
    if (fileRef.current) fileRef.current.value = "";
  };

  const run = (dryRun: boolean) => {
    if (!file || subjectId === null) return;
    setError(null);
    importCsv.mutate(
      { file, subject_id: subjectId, class_id: classId, dry_run: dryRun },
      {
        onSuccess: (result) => {
          setReport(result);
          if (result.committed) toast.success(t("import_done", { count: result.created }));
        },
        onError: (e) => setError(isApiError(e) ? e.message : tErrors("generic")),
      },
    );
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          reset();
          onClose();
        }
      }}
    >
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("import_questions")}</DialogTitle>
          <DialogDescription>{t("import_hint")}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-1">
              <Label>{t("subject")}</Label>
              <OptionSelect
                label={t("subject")}
                className="sm:w-full"
                placeholder={t("choose_subject")}
                options={lookups.data?.subjects.map((s) => ({ id: s.id, label: s.name }))}
                value={subjectId}
                onChange={setSubjectId}
              />
            </div>
            <div className="grid gap-1">
              <Label>{t("class")}</Label>
              <OptionSelect
                label={t("class")}
                className="sm:w-full"
                allowEmpty
                emptyLabel={t("any_class")}
                options={lookups.data?.classes.map((c) => ({ id: c.id, label: c.name }))}
                value={classId}
                onChange={setClassId}
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileRef}
              type="file"
              accept=".csv,text/csv"
              aria-label={t("csv_file")}
              className="text-sm"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setReport(null);
              }}
            />
            <Button
              variant="ghost"
              size="sm"
              onClick={() =>
                void onlineExamsApi.importTemplate().catch(() => toast.error(tErrors("generic")))
              }
            >
              <Download data-icon="inline-start" aria-hidden />
              {t("download_template")}
            </Button>
          </div>
          {error ? (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}
          {report ? <ImportReportView report={report} /> : null}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {tCommon("close")}
          </Button>
          <Button
            variant="outline"
            disabled={!file || subjectId === null || importCsv.isPending}
            onClick={() => run(true)}
          >
            {t("validate")}
          </Button>
          <Button
            disabled={!file || subjectId === null || importCsv.isPending || !canImport}
            onClick={() => run(false)}
          >
            {importCsv.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("import")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ImportReportView({ report }: { report: QuestionImportReport }) {
  const t = useTranslations("onlineExams");
  const ok = report.errors.length === 0;
  return (
    <div className="grid gap-2">
      <Alert variant={ok ? "default" : "destructive"}>
        <AlertTitle>
          {report.committed
            ? t("import_done", { count: report.created })
            : ok
              ? t("import_valid", { count: report.valid_rows })
              : t("import_invalid", { count: report.errors.length })}
        </AlertTitle>
        <AlertDescription>
          {t("import_summary", { total: report.total_rows, valid: report.valid_rows })}
        </AlertDescription>
      </Alert>
      {report.errors.length > 0 ? (
        <div className="max-h-64 overflow-auto rounded-md border">
          <Table aria-label={t("import_errors")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("row")}</TableHead>
                <TableHead>{t("column")}</TableHead>
                <TableHead>{t("problem")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {report.errors.map((e, i) => (
                <TableRow key={`${e.row}-${e.column ?? ""}-${i}`}>
                  <TableCell className="tabular-nums">{e.row}</TableCell>
                  <TableCell>{e.column ?? "—"}</TableCell>
                  <TableCell>{e.message}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      ) : null}
    </div>
  );
}
