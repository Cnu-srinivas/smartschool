"use client";

import { ListPlus, Lock, Pencil, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { useDataTableState } from "@/components/data-table";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { usePermission } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamItems, useExamMutations, useOnlineExamLookups, useQuestions } from "../api";
import { QUESTION_TYPES, type ExamItem, type OnlineExam, type QuestionType } from "../schemas";
import { SanitizedHtml } from "./shared";

const MARKS_RE = /^\d{1,4}(\.\d{1,2})?$/;

export function ExamQuestionsPanel({ exam }: { exam: OnlineExam }) {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const items = useExamItems(exam.id);
  const { removeItem } = useExamMutations(exam.id);
  const canEdit = usePermission("online_exam_question", "edit");
  const frozen = exam.attempt_count > 0 || exam.results_published;
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<ExamItem | null>(null);
  const [removing, setRemoving] = useState<ExamItem | null>(null);

  if (items.isPending) return <Skeleton className="h-48 w-full" />;
  if (items.isError) return <ErrorState error={items.error} onRetry={() => void items.refetch()} />;

  return (
    <div className="space-y-3">
      {frozen ? (
        <Alert>
          <Lock aria-hidden />
          <AlertDescription>{t("questions_frozen")}</AlertDescription>
        </Alert>
      ) : null}
      {canEdit ? (
        <div className="flex justify-end">
          <Button disabled={frozen} onClick={() => setAdding(true)}>
            <ListPlus data-icon="inline-start" aria-hidden />
            {t("add_from_bank")}
          </Button>
        </div>
      ) : null}
      {items.data.length === 0 ? (
        <EmptyState title={t("no_exam_questions")} description={t("no_exam_questions_hint")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("tab_questions")}>
            <TableHeader>
              <TableRow>
                <TableHead className="w-12">#</TableHead>
                <TableHead>{t("question")}</TableHead>
                <TableHead>{t("question_type")}</TableHead>
                <TableHead className="text-end">{t("marks")}</TableHead>
                <TableHead className="text-end">{t("negative_marks")}</TableHead>
                {canEdit ? <TableHead className="w-24" /> : null}
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.data.map((item, index) => (
                <TableRow key={item.id}>
                  <TableCell className="tabular-nums">{index + 1}</TableCell>
                  <TableCell className="max-w-xl">
                    <SanitizedHtml html={item.question.question_html} className="line-clamp-2" />
                    <span className="text-xs text-muted-foreground">
                      {item.question.subject_name}
                    </span>
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline">{t(`type.${item.question.question_type}`)}</Badge>
                  </TableCell>
                  <TableCell className="text-end tabular-nums">{item.marks}</TableCell>
                  <TableCell className="text-end tabular-nums">
                    {exam.negative_marking ? item.negative_marks : "—"}
                  </TableCell>
                  {canEdit ? (
                    <TableCell>
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={t("edit_marks")}
                          disabled={frozen}
                          onClick={() => setEditing(item)}
                        >
                          <Pencil aria-hidden />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={t("remove_question")}
                          disabled={frozen}
                          onClick={() => setRemoving(item)}
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      </div>
                    </TableCell>
                  ) : null}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <AddQuestionsDialog exam={exam} open={adding} onClose={() => setAdding(false)} />
      <ItemMarksDialog exam={exam} item={editing} onClose={() => setEditing(null)} />
      {removing ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setRemoving(null)}
          title={t("remove_question_title")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={removeItem.isPending}
          onConfirm={() =>
            removeItem.mutate(
              { id: exam.id, itemId: removing.id },
              {
                onSuccess: () => {
                  toast.success(t("question_removed"));
                  setRemoving(null);
                },
              },
            )
          }
        />
      ) : null}
    </div>
  );
}

function AddQuestionsDialog({
  exam,
  open,
  onClose,
}: {
  exam: OnlineExam;
  open: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSize: 10, defaultSort: "-created_at" });
  const lookups = useOnlineExamLookups();
  const [subjectId, setSubjectId] = useState<number | null>(null);
  const [type, setType] = useState<QuestionType | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [marks, setMarks] = useState("1");
  const [negative, setNegative] = useState("0");
  const { addItems } = useExamMutations(exam.id);
  const questions = useQuestions(
    {
      ...table.params,
      subject_id: subjectId ?? undefined,
      question_type: type ?? undefined,
      exclude_exam_id: exam.id,
    },
    open,
  );

  useEffect(() => {
    if (open) {
      setSelected([]);
      setMarks("1");
      setNegative("0");
    }
  }, [open]);

  const marksValid =
    MARKS_RE.test(marks) &&
    Number(marks) > 0 &&
    MARKS_RE.test(negative) &&
    Number(negative) <= Number(marks);
  const pageItems = useMemo(() => questions.data?.items ?? [], [questions.data]);
  const pages = Math.max(1, Math.ceil((questions.data?.total ?? 0) / table.size));

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{t("add_from_bank")}</DialogTitle>
          <DialogDescription>{t("add_from_bank_hint")}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap gap-2">
          <Input
            className="w-full sm:w-56"
            value={table.search}
            onChange={(e) => table.setSearch(e.target.value)}
            placeholder={t("search_questions")}
            aria-label={t("search_questions")}
          />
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
        </div>
        <div className="max-h-[45vh] overflow-y-auto rounded-md border">
          {questions.isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : questions.isError ? (
            <ErrorState error={questions.error} onRetry={() => void questions.refetch()} />
          ) : pageItems.length === 0 ? (
            <EmptyState title={t("no_questions_found")} />
          ) : (
            <ul className="divide-y">
              {pageItems.map((q) => (
                <li key={q.id}>
                  <label className="flex cursor-pointer items-start gap-3 p-3 hover:bg-muted/50">
                    <Checkbox
                      className="mt-1"
                      checked={selected.includes(q.id)}
                      onCheckedChange={(checked) =>
                        setSelected((prev) =>
                          checked === true ? [...prev, q.id] : prev.filter((id) => id !== q.id),
                        )
                      }
                      aria-label={t("select_question", { id: q.id })}
                    />
                    <div className="min-w-0 flex-1 space-y-1">
                      <SanitizedHtml html={q.question_html} className="line-clamp-2" />
                      <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
                        <Badge variant="outline">{t(`type.${q.question_type}`)}</Badge>
                        <span>{q.subject_name}</span>
                        <span>{t(`level_${q.level}`)}</span>
                      </div>
                    </div>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex items-center justify-between gap-2 text-sm">
          <span className="text-muted-foreground">
            {t("selected_count", { count: selected.length })}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={table.page <= 1}
              onClick={() => table.setPage(table.page - 1)}
            >
              {t("previous")}
            </Button>
            <span className="tabular-nums">
              {table.page} / {pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={table.page >= pages}
              onClick={() => table.setPage(table.page + 1)}
            >
              {t("next")}
            </Button>
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="grid gap-1">
            <Label htmlFor="oe-marks">{t("marks_each")}</Label>
            <Input
              id="oe-marks"
              inputMode="decimal"
              value={marks}
              onChange={(e) => setMarks(e.target.value)}
              aria-invalid={!marksValid}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="oe-negative">{t("negative_marks_each")}</Label>
            <Input
              id="oe-negative"
              inputMode="decimal"
              value={negative}
              disabled={!exam.negative_marking}
              onChange={(e) => setNegative(e.target.value)}
              aria-invalid={!marksValid}
            />
            {!exam.negative_marking ? (
              <p className="text-xs text-muted-foreground">{t("negative_marking_off")}</p>
            ) : null}
          </div>
        </div>
        {!marksValid ? <p className="text-sm text-destructive">{t("marks_invalid")}</p> : null}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            disabled={selected.length === 0 || !marksValid || addItems.isPending}
            onClick={() =>
              addItems.mutate(
                {
                  id: exam.id,
                  body: {
                    question_ids: selected,
                    marks,
                    negative_marks: exam.negative_marking ? negative : "0",
                  },
                },
                {
                  onSuccess: () => {
                    toast.success(t("questions_added", { count: selected.length }));
                    onClose();
                  },
                },
              )
            }
          >
            {t("add_selected")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ItemMarksDialog({
  exam,
  item,
  onClose,
}: {
  exam: OnlineExam;
  item: ExamItem | null;
  onClose: () => void;
}) {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const { updateItem } = useExamMutations(exam.id);
  const [marks, setMarks] = useState("");
  const [negative, setNegative] = useState("");
  const [position, setPosition] = useState("0");

  useEffect(() => {
    if (item) {
      setMarks(item.marks);
      setNegative(item.negative_marks);
      setPosition(String(item.sort_order));
    }
  }, [item]);

  const valid =
    MARKS_RE.test(marks) &&
    Number(marks) > 0 &&
    MARKS_RE.test(negative) &&
    Number(negative) <= Number(marks) &&
    /^\d{1,5}$/.test(position);

  return (
    <Dialog open={item !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("edit_marks")}</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="grid gap-1">
            <Label htmlFor="item-marks">{t("marks")}</Label>
            <Input
              id="item-marks"
              inputMode="decimal"
              value={marks}
              onChange={(e) => setMarks(e.target.value)}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="item-negative">{t("negative_marks")}</Label>
            <Input
              id="item-negative"
              inputMode="decimal"
              value={negative}
              disabled={!exam.negative_marking}
              onChange={(e) => setNegative(e.target.value)}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="item-position">{t("position")}</Label>
            <Input
              id="item-position"
              inputMode="numeric"
              value={position}
              onChange={(e) => setPosition(e.target.value)}
            />
          </div>
        </div>
        {!valid ? <p className="text-sm text-destructive">{t("marks_invalid")}</p> : null}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            disabled={!valid || updateItem.isPending || item === null}
            onClick={() =>
              item &&
              updateItem.mutate(
                {
                  id: exam.id,
                  itemId: item.id,
                  body: { marks, negative_marks: negative, sort_order: Number(position) },
                },
                {
                  onSuccess: () => {
                    toast.success(t("marks_saved"));
                    onClose();
                  },
                },
              )
            }
          >
            {tCommon("save")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
