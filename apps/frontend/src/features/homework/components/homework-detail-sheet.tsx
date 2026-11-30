"use client";

import { Loader2, Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { usePermission } from "@/lib/permissions";

import { homeworkApi, useHomework, useHomeworkMutation, useHomeworkRoster } from "../api";
import {
  marksError,
  type Homework,
  type HomeworkEvaluationStatus,
  type HomeworkRosterRow,
  type HomeworkSubmission,
} from "../schemas";
import { FileList, SafeHtml, StudentStateBadge } from "./shared";

interface Draft {
  status: HomeworkEvaluationStatus;
  marks: string;
  grade: string;
  remarks: string;
}

function draftOf(row: HomeworkRosterRow): Draft {
  return {
    status: row.evaluation?.status ?? "completed",
    marks: row.evaluation?.marks ?? "",
    grade: row.evaluation?.grade ?? "",
    remarks: row.evaluation?.remarks ?? "",
  };
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function SubmissionCell({
  homeworkId,
  submission,
}: {
  homeworkId: number;
  submission: HomeworkSubmission;
}) {
  const t = useTranslations("homework");
  return (
    <div className="space-y-1">
      <div className="text-xs text-muted-foreground">
        <DateText value={submission.submitted_at} withTime />
        {submission.revision > 1 ? ` · ${t("revision", { n: submission.revision })}` : ""}
      </div>
      {submission.message ? (
        <p className="line-clamp-3 text-sm whitespace-pre-line">{submission.message}</p>
      ) : null}
      <FileList
        files={submission.files}
        onDownload={(file) => homeworkApi.downloadSubmissionFile(homeworkId, submission.id, file)}
      />
    </div>
  );
}

function Summary({ hw }: { hw: Homework }) {
  const t = useTranslations("homework");
  return (
    <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
      {(
        [
          ["students", hw.stats.students],
          ["submitted", hw.stats.submitted],
          ["late_count", hw.stats.late],
          ["evaluated", hw.stats.evaluated],
        ] as const
      ).map(([key, value]) => (
        <div key={key} className="rounded-md border p-2">
          <dt className="text-xs text-muted-foreground">{t(key)}</dt>
          <dd className="text-lg font-semibold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function EvaluationGrid({ hw }: { hw: Homework }) {
  const t = useTranslations("homework");
  const roster = useHomeworkRoster(hw.id);
  const canEvaluate = usePermission("homework_evaluation", "add");
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [dirty, setDirty] = useState<Set<number>>(new Set());
  const [evaluatedOn, setEvaluatedOn] = useState<string>(today());
  const save = useHomeworkMutation(homeworkApi.saveEvaluations.bind(null, hw.id));

  const rows = useMemo(() => roster.data?.items ?? [], [roster.data]);
  useEffect(() => {
    setDrafts(Object.fromEntries(rows.map((r) => [r.student.id, draftOf(r)])));
    setDirty(new Set());
  }, [rows]);

  const update = (row: HomeworkRosterRow, patch: Partial<Draft>) => {
    const studentId = row.student.id;
    setDrafts((current) => ({
      ...current,
      [studentId]: { ...(current[studentId] ?? draftOf(row)), ...patch },
    }));
    setDirty((current) => new Set(current).add(studentId));
  };

  const errors = Object.fromEntries(
    [...dirty].map((id) => [id, marksError(drafts[id]?.marks ?? "", hw.max_marks)]),
  );
  const hasErrors = Object.values(errors).some(Boolean);

  const onSave = () => {
    const items = [...dirty].flatMap((studentId) => {
      const d = drafts[studentId];
      if (!d) return [];
      return {
        student_id: studentId,
        status: d.status,
        marks: d.marks.trim() === "" ? null : d.marks.trim(),
        grade: d.grade.trim() || null,
        remarks: d.remarks.trim() || null,
      };
    });
    save.mutate(
      { evaluated_on: evaluatedOn, items },
      {
        onSuccess: (result) => {
          toast.success(t("evaluations_saved", { count: result.created + result.updated }));
          setDirty(new Set());
        },
      },
    );
  };

  if (roster.isPending) return <Skeleton className="h-48 w-full" />;
  if (roster.isError)
    return <ErrorState error={roster.error} onRetry={() => void roster.refetch()} />;
  if (rows.length === 0) return <EmptyState title={t("no_students")} />;

  return (
    <div className="space-y-3">
      {canEvaluate ? (
        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1">
            <label htmlFor="homework-evaluated-on" className="text-sm font-medium">
              {t("evaluated_on")}
            </label>
            <DatePicker
              id="homework-evaluated-on"
              value={evaluatedOn}
              onChange={(v) => setEvaluatedOn(v ?? today())}
              clearable={false}
            />
          </div>
          <Button
            className="ms-auto"
            onClick={onSave}
            disabled={dirty.size === 0 || hasErrors || save.isPending}
          >
            {save.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Save aria-hidden />
            )}
            {t("save_evaluations", { count: dirty.size })}
          </Button>
        </div>
      ) : null}
      <div className="overflow-x-auto rounded-md border">
        <Table aria-label={t("submissions")}>
          <TableHeader>
            <TableRow>
              <TableHead>{t("student")}</TableHead>
              <TableHead>{t("state")}</TableHead>
              <TableHead>{t("submission")}</TableHead>
              <TableHead>{t("evaluation_status")}</TableHead>
              <TableHead>{t("marks")}</TableHead>
              <TableHead>{t("grade")}</TableHead>
              <TableHead>{t("remarks")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => {
              const d = drafts[row.student.id] ?? draftOf(row);
              const error = errors[row.student.id];
              return (
                <TableRow key={row.student.id}>
                  <TableCell className="min-w-40">
                    <div className="font-medium">{row.student.full_name}</div>
                    <div className="text-xs text-muted-foreground">
                      {row.student.admission_no}
                      {row.student.roll_no ? ` · ${t("roll", { roll: row.student.roll_no })}` : ""}
                    </div>
                  </TableCell>
                  <TableCell>
                    <StudentStateBadge state={row.state} />
                  </TableCell>
                  <TableCell className="min-w-56">
                    {row.submission ? (
                      <SubmissionCell homeworkId={hw.id} submission={row.submission} />
                    ) : (
                      <span className="text-sm text-muted-foreground">{t("not_submitted")}</span>
                    )}
                  </TableCell>
                  <TableCell>
                    <Select
                      value={d.status}
                      disabled={!canEvaluate}
                      onValueChange={(v) => update(row, { status: v as HomeworkEvaluationStatus })}
                    >
                      <SelectTrigger
                        className="w-36"
                        aria-label={t("evaluation_status_for", { name: row.student.full_name })}
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="completed">{t("evaluation.completed")}</SelectItem>
                        <SelectItem value="incomplete">{t("evaluation.incomplete")}</SelectItem>
                      </SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell>
                    <Input
                      className="w-24"
                      dir="ltr"
                      inputMode="decimal"
                      value={d.marks}
                      disabled={!canEvaluate || hw.max_marks === null}
                      placeholder={hw.max_marks ? `/ ${hw.max_marks}` : "—"}
                      aria-label={t("marks_for", { name: row.student.full_name })}
                      aria-invalid={Boolean(error)}
                      onChange={(e) => update(row, { marks: e.target.value })}
                    />
                    {error ? (
                      <p className="mt-1 text-xs text-destructive">
                        {t(`marks_errors.${error}` as "marks_errors.invalid_number", {
                          max: hw.max_marks ?? "",
                        })}
                      </p>
                    ) : null}
                  </TableCell>
                  <TableCell>
                    <Input
                      className="w-20"
                      value={d.grade}
                      maxLength={20}
                      disabled={!canEvaluate}
                      aria-label={t("grade_for", { name: row.student.full_name })}
                      onChange={(e) => update(row, { grade: e.target.value })}
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      className="min-w-48"
                      value={d.remarks}
                      maxLength={2000}
                      disabled={!canEvaluate}
                      aria-label={t("remarks_for", { name: row.student.full_name })}
                      onChange={(e) => update(row, { remarks: e.target.value })}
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

/** Homework detail: description, attachments, and the class roster with evaluation. */
export function HomeworkDetailSheet({
  homeworkId,
  onOpenChange,
}: {
  homeworkId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("homework");
  const query = useHomework(homeworkId);
  const hw = query.data;
  return (
    <Sheet open={homeworkId !== null} onOpenChange={onOpenChange}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-5xl">
        <SheetHeader>
          <SheetTitle>{hw?.title ?? t("homework")}</SheetTitle>
          {hw ? (
            <SheetDescription>
              {hw.class_section.label} · {hw.subject.name} · {t("due")}{" "}
              <DateText value={hw.due_date} />
            </SheetDescription>
          ) : null}
        </SheetHeader>
        <div className="space-y-4 px-4 pb-6">
          {query.isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : query.isError ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : hw ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <StatusBadge
                  status={hw.is_closed ? "closed" : "open"}
                  label={hw.is_closed ? t("closed") : t("open")}
                  tone={hw.is_closed ? "neutral" : "success"}
                />
                <span className="text-muted-foreground">
                  {t("assigned_on")} <DateText value={hw.assign_date} />
                </span>
                {hw.max_marks ? (
                  <span className="text-muted-foreground">
                    {t("max_marks")}: {hw.max_marks}
                  </span>
                ) : null}
                {hw.staff ? <span className="text-muted-foreground">{hw.staff.name}</span> : null}
              </div>
              <Summary hw={hw} />
              <Tabs defaultValue="submissions">
                <TabsList>
                  <TabsTrigger value="submissions">{t("submissions")}</TabsTrigger>
                  <TabsTrigger value="details">{t("details")}</TabsTrigger>
                </TabsList>
                <TabsContent value="submissions" className="pt-3">
                  <EvaluationGrid hw={hw} />
                </TabsContent>
                <TabsContent value="details" className="space-y-3 pt-3">
                  <SafeHtml html={hw.description} />
                  <FileList
                    files={hw.attachments}
                    onDownload={(file) => homeworkApi.downloadAttachment(hw.id, file)}
                  />
                </TabsContent>
              </Tabs>
            </>
          ) : null}
        </div>
      </SheetContent>
    </Sheet>
  );
}
