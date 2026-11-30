"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Check, ClipboardCheck, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { usePermission } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { useAttemptDetail, useExamAttempts, useExamMutations } from "../api";
import type { Attempt, OnlineExam, ReviewItem } from "../schemas";
import { signedMarks } from "../utils";
import { AttachmentLink, SanitizedHtml } from "./shared";

export function ExamAttemptsPanel({ exam }: { exam: OnlineExam }) {
  const t = useTranslations("onlineExams");
  const table = useDataTableState({ defaultSort: "-started_at" });
  const [pendingOnly, setPendingOnly] = useState(false);
  const query = useExamAttempts(exam.id, {
    ...table.params,
    pending_evaluation: pendingOnly || undefined,
  });
  const [reviewing, setReviewing] = useState<number | null>(null);

  const columns = useMemo<ColumnDef<Attempt>[]>(
    () => [
      { accessorKey: "admission_no", header: t("admission_no") },
      { accessorKey: "student_name", header: t("student"), enableHiding: false },
      { accessorKey: "class_section_label", header: t("class_section") },
      { accessorKey: "attempt_no", header: t("attempt_no") },
      {
        accessorKey: "started_at",
        header: t("started_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.started_at} withTime />,
      },
      {
        accessorKey: "submitted_at",
        header: t("submitted_at"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.submitted_at ? (
            <span className="inline-flex items-center gap-1">
              <DateText value={row.original.submitted_at} withTime />
              {row.original.auto_submitted ? (
                <Badge variant="outline">{t("auto_submitted")}</Badge>
              ) : null}
            </span>
          ) : (
            "—"
          ),
      },
      {
        accessorKey: "score",
        header: t("score"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.score === null
            ? "—"
            : `${row.original.score} / ${row.original.max_score ?? "—"}`,
      },
      {
        id: "state",
        header: t("status_label"),
        meta: {
          csv: (row) =>
            row.status === "in_progress"
              ? t("attempt_status.in_progress")
              : row.pending_evaluation
                ? t("result_status.pending_evaluation")
                : t("attempt_status.submitted"),
        },
        cell: ({ row }) =>
          row.original.status === "in_progress" ? (
            <StatusBadge status="in_progress" label={t("attempt_status.in_progress")} tone="info" />
          ) : row.original.pending_evaluation ? (
            <StatusBadge
              status="pending"
              label={t("result_status.pending_evaluation")}
              tone="warning"
            />
          ) : (
            <StatusBadge status="submitted" label={t("attempt_status.submitted")} tone="success" />
          ),
      },
    ],
    [t],
  );

  return (
    <div className="space-y-3">
      <DataTable
        label={t("tab_attempts")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={`online-exam-${exam.id}-attempts`}
        toolbar={
          <label className="flex items-center gap-2 text-sm">
            <Switch
              checked={pendingOnly}
              onCheckedChange={(v) => {
                setPendingOnly(v);
                table.resetPage();
              }}
            />
            {t("pending_only")}
          </label>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: row.pending_evaluation ? t("evaluate") : t("review"),
                icon: ClipboardCheck,
                onSelect: () => setReviewing(row.id),
              },
            ]}
          />
        )}
      />
      <AttemptReviewSheet exam={exam} attemptId={reviewing} onClose={() => setReviewing(null)} />
    </div>
  );
}

export function AttemptReviewSheet({
  exam,
  attemptId,
  onClose,
}: {
  exam: OnlineExam;
  attemptId: number | null;
  onClose: () => void;
}) {
  const t = useTranslations("onlineExams");
  const detail = useAttemptDetail(exam.id, attemptId);
  const canEvaluate = usePermission("online_exam", "edit") && !exam.results_published;

  return (
    <Sheet open={attemptId !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>
            {detail.data
              ? t("attempt_title", {
                  name: detail.data.student_name,
                  n: detail.data.attempt_no,
                })
              : t("review")}
          </SheetTitle>
          {detail.data ? (
            <SheetDescription>
              {detail.data.score === null
                ? t("not_scored")
                : t("score_line", {
                    score: detail.data.score,
                    max: detail.data.max_score ?? "—",
                    percentage: detail.data.percentage ?? "—",
                  })}
              {detail.data.pending_evaluation ? ` · ${t("result_status.pending_evaluation")}` : ""}
            </SheetDescription>
          ) : null}
        </SheetHeader>
        <div className="space-y-4 px-4 pb-6">
          {detail.isPending ? (
            <Skeleton className="h-64 w-full" />
          ) : detail.isError ? (
            <ErrorState error={detail.error} onRetry={() => void detail.refetch()} />
          ) : (
            detail.data.items.map((item) => (
              <ReviewCard
                key={item.item_id}
                item={item}
                examId={exam.id}
                attemptId={detail.data.id}
                canEvaluate={canEvaluate && detail.data.status === "submitted"}
              />
            ))
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

/** One question of an attempt: the student's answer, the key, marks (and the evaluation form). */
export function ReviewCard({
  item,
  examId,
  attemptId,
  canEvaluate = false,
}: {
  item: ReviewItem;
  examId?: number;
  attemptId?: number;
  canEvaluate?: boolean;
}) {
  const t = useTranslations("onlineExams");
  return (
    <article
      className={cn(
        "space-y-2 rounded-lg border p-3",
        item.needs_evaluation && "border-amber-500/60",
      )}
      aria-label={t("question_n", { n: item.position })}
    >
      <header className="flex flex-wrap items-start justify-between gap-2">
        <span className="text-sm font-medium">{t("question_n", { n: item.position })}</span>
        <span className="text-sm tabular-nums">
          {signedMarks(item.marks_awarded)} / {item.marks}
        </span>
      </header>
      <SanitizedHtml html={item.question_html} />
      {item.image_url ? (
        // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
        <img src={item.image_url} alt="" className="max-h-64 rounded-md border object-contain" />
      ) : null}
      {item.options.length > 0 ? (
        <ul className="grid gap-1">
          {item.options.map((option) => (
            <li
              key={option.id}
              className={cn(
                "flex items-center gap-2 rounded-md border px-2 py-1 text-sm",
                option.is_correct && "border-emerald-500/60 bg-emerald-500/10",
                option.selected && !option.is_correct && "border-destructive/60 bg-destructive/10",
              )}
            >
              {option.is_correct ? (
                <Check className="size-4 text-emerald-600" aria-label={t("correct_option")} />
              ) : option.selected ? (
                <X className="size-4 text-destructive" aria-label={t("wrong_option")} />
              ) : (
                <span className="size-4" aria-hidden />
              )}
              <span>{option.text}</span>
              {option.selected ? (
                <Badge variant="outline" className="ms-auto">
                  {t("chosen")}
                </Badge>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <div className="space-y-2">
          {/* Plain text: React escapes it. */}
          <p className="rounded-md bg-muted/50 p-2 text-sm whitespace-pre-wrap">
            {item.answer_text || t("no_answer")}
          </p>
          {item.attachment ? <AttachmentLink file={item.attachment} /> : null}
        </div>
      )}
      {!item.answered && item.options.length > 0 ? (
        <p className="text-xs text-muted-foreground">{t("not_answered_no_penalty")}</p>
      ) : null}
      {item.remark ? (
        <p className="text-sm">
          <span className="font-medium">{t("remark")}: </span>
          {item.remark}
        </p>
      ) : null}
      {item.explanation_html ? (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">{t("explanation")}</summary>
          <SanitizedHtml html={item.explanation_html} className="pt-1" />
        </details>
      ) : null}
      {canEvaluate &&
      item.question_type === "descriptive" &&
      item.answered &&
      examId &&
      attemptId ? (
        <EvaluationForm item={item} examId={examId} attemptId={attemptId} />
      ) : null}
    </article>
  );
}

const MARKS_RE = /^\d{1,4}(\.\d{1,2})?$/;

function EvaluationForm({
  item,
  examId,
  attemptId,
}: {
  item: ReviewItem;
  examId: number;
  attemptId: number;
}) {
  const t = useTranslations("onlineExams");
  const { evaluate } = useExamMutations(examId);
  const [marks, setMarks] = useState(item.marks_awarded ?? "");
  const [remark, setRemark] = useState(item.remark ?? "");
  useEffect(() => {
    setMarks(item.marks_awarded ?? "");
    setRemark(item.remark ?? "");
  }, [item.marks_awarded, item.remark]);
  const valid = MARKS_RE.test(marks) && Number(marks) <= Number(item.marks);
  const id = `eval-${item.item_id}`;

  return (
    <form
      className="grid gap-2 rounded-md bg-muted/40 p-2 sm:grid-cols-[8rem_1fr_auto] sm:items-end"
      onSubmit={(event) => {
        event.preventDefault();
        if (!valid) return;
        evaluate.mutate(
          {
            id: examId,
            attemptId,
            itemId: item.item_id,
            body: { marks, remark: remark.trim() === "" ? null : remark.trim() },
          },
          { onSuccess: () => toast.success(t("evaluation_saved")) },
        );
      }}
    >
      <div className="grid gap-1">
        <Label htmlFor={`${id}-marks`}>{t("marks_out_of", { max: item.marks })}</Label>
        <Input
          id={`${id}-marks`}
          inputMode="decimal"
          value={marks}
          aria-invalid={marks !== "" && !valid}
          onChange={(e) => setMarks(e.target.value)}
        />
      </div>
      <div className="grid gap-1">
        <Label htmlFor={`${id}-remark`}>{t("remark")}</Label>
        <Textarea
          id={`${id}-remark`}
          rows={1}
          maxLength={2000}
          value={remark}
          onChange={(e) => setRemark(e.target.value)}
        />
      </div>
      <Button type="submit" disabled={!valid || evaluate.isPending}>
        {t("save_marks")}
      </Button>
    </form>
  );
}
