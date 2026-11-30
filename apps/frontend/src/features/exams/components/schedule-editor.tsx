"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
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

import { useExamSubjectOptions, useExamSubjects, useSubjectMutations } from "../api";
import type { Exam, ExamSubject, ExamSubjectInput } from "../schemas";

const MARKS_RE = /^\d{1,4}(\.\d{1,2})?$/;

interface Draft {
  id: number | null;
  subject_id: number | null;
  form: ExamSubjectInput;
}

const EMPTY: ExamSubjectInput = {
  exam_date: null,
  start_time: null,
  duration_minutes: null,
  room: null,
  max_marks: "100",
  pass_marks: "33",
  credit_hours: "0",
};

export function scheduleProblems(form: ExamSubjectInput): string[] {
  const problems: string[] = [];
  if (!MARKS_RE.test(form.max_marks) || Number(form.max_marks) <= 0)
    problems.push("invalid_max_marks");
  if (!MARKS_RE.test(form.pass_marks)) problems.push("invalid_pass_marks");
  else if (Number(form.pass_marks) > Number(form.max_marks)) problems.push("pass_above_max");
  if (!/^\d{1,2}(\.\d{1,2})?$/.test(form.credit_hours)) problems.push("invalid_credit_hours");
  return problems;
}

export function ScheduleEditor({
  exam,
  classSectionId,
}: {
  exam: Exam;
  classSectionId: number | null;
}) {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const subjects = useExamSubjects(exam.id, classSectionId);
  const options = useExamSubjectOptions();
  const { create, update, remove } = useSubjectMutations(exam.id);
  const canEdit = usePermission("exam_subject", "edit") && !exam.is_published;
  const [draft, setDraft] = useState<Draft | null>(null);

  if (classSectionId === null) return <EmptyState title={t("pick_class_section")} />;
  if (subjects.isPending) return <Skeleton className="h-32 w-full" />;
  if (subjects.error)
    return <ErrorState error={subjects.error} onRetry={() => void subjects.refetch()} />;

  const problems = draft ? scheduleProblems(draft.form) : [];
  const set = (patch: Partial<ExamSubjectInput>) =>
    setDraft((d) => (d ? { ...d, form: { ...d.form, ...patch } } : d));
  const submit = () => {
    if (!draft) return;
    const done = {
      onSuccess: () => {
        toast.success(t("paper_saved"));
        setDraft(null);
      },
    };
    if (draft.id === null) {
      if (draft.subject_id === null) return;
      create.mutate(
        { ...draft.form, class_section_id: classSectionId, subject_id: draft.subject_id },
        done,
      );
    } else {
      update.mutate({ id: draft.id, body: draft.form }, done);
    }
  };
  const edit = (row: ExamSubject) =>
    setDraft({
      id: row.id,
      subject_id: row.subject_id,
      form: {
        exam_date: row.exam_date,
        start_time: row.start_time?.slice(0, 5) ?? null,
        duration_minutes: row.duration_minutes,
        room: row.room,
        max_marks: row.max_marks,
        pass_marks: row.pass_marks,
        credit_hours: row.credit_hours,
      },
    });

  return (
    <div className="flex flex-col gap-3 pt-2">
      {canEdit ? (
        <div>
          <Button size="sm" onClick={() => setDraft({ id: null, subject_id: null, form: EMPTY })}>
            <Plus data-icon="inline-start" aria-hidden />
            {t("add_paper")}
          </Button>
        </div>
      ) : null}
      {subjects.data.length === 0 ? (
        <EmptyState title={t("no_papers")} description={t("no_papers_hint")} />
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <Table aria-label={t("tab_schedule")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("subject")}</TableHead>
                <TableHead>{t("date")}</TableHead>
                <TableHead>{t("start_time")}</TableHead>
                <TableHead>{t("duration")}</TableHead>
                <TableHead>{t("room")}</TableHead>
                <TableHead className="text-end">{t("max_marks")}</TableHead>
                <TableHead className="text-end">{t("pass_marks")}</TableHead>
                <TableHead className="text-end">{t("credit_hours")}</TableHead>
                <TableHead className="text-end">{t("marks_entered")}</TableHead>
                <TableHead className="w-20" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {subjects.data.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="font-medium">{row.subject_name}</TableCell>
                  <TableCell>{row.exam_date ?? "-"}</TableCell>
                  <TableCell>{row.start_time?.slice(0, 5) ?? "-"}</TableCell>
                  <TableCell>
                    {row.duration_minutes ? t("minutes", { count: row.duration_minutes }) : "-"}
                  </TableCell>
                  <TableCell>{row.room ?? "-"}</TableCell>
                  <TableCell className="text-end">{row.max_marks}</TableCell>
                  <TableCell className="text-end">{row.pass_marks}</TableCell>
                  <TableCell className="text-end">{row.credit_hours}</TableCell>
                  <TableCell className="text-end">{row.marks_entered}</TableCell>
                  <TableCell>
                    {canEdit ? (
                      <div className="flex justify-end gap-1">
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("edit")}
                          onClick={() => edit(row)}
                        >
                          <Pencil aria-hidden />
                        </Button>
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("delete")}
                          disabled={row.marks_entered > 0}
                          onClick={() =>
                            remove.mutate(row.id, {
                              onSuccess: () => toast.success(t("paper_deleted")),
                            })
                          }
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      </div>
                    ) : null}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <Dialog open={draft !== null} onOpenChange={(open) => !open && setDraft(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{draft?.id ? t("edit_paper") : t("add_paper")}</DialogTitle>
          </DialogHeader>
          {draft ? (
            <div className="grid gap-3">
              {draft.id === null ? (
                <div className="grid gap-1">
                  <Label>{t("subject")}</Label>
                  <OptionSelect
                    label={t("subject")}
                    className="sm:w-full"
                    options={options.data}
                    value={draft.subject_id}
                    onChange={(v) => setDraft({ ...draft, subject_id: v })}
                  />
                </div>
              ) : null}
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="grid gap-1">
                  <Label>{t("date")}</Label>
                  <DatePicker
                    value={draft.form.exam_date}
                    onChange={(v) => set({ exam_date: v })}
                    aria-label={t("date")}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="paper-time">{t("start_time")}</Label>
                  <Input
                    id="paper-time"
                    type="time"
                    value={draft.form.start_time ?? ""}
                    onChange={(e) => set({ start_time: e.target.value || null })}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="paper-duration">{t("duration_minutes")}</Label>
                  <Input
                    id="paper-duration"
                    type="number"
                    min={1}
                    max={1440}
                    value={draft.form.duration_minutes ?? ""}
                    onChange={(e) =>
                      set({ duration_minutes: e.target.value ? Number(e.target.value) : null })
                    }
                  />
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-4">
                <div className="grid gap-1">
                  <Label htmlFor="paper-room">{t("room")}</Label>
                  <Input
                    id="paper-room"
                    maxLength={50}
                    value={draft.form.room ?? ""}
                    onChange={(e) => set({ room: e.target.value || null })}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="paper-max">{t("max_marks")}</Label>
                  <Input
                    id="paper-max"
                    inputMode="decimal"
                    value={draft.form.max_marks}
                    onChange={(e) => set({ max_marks: e.target.value })}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="paper-pass">{t("pass_marks")}</Label>
                  <Input
                    id="paper-pass"
                    inputMode="decimal"
                    value={draft.form.pass_marks}
                    onChange={(e) => set({ pass_marks: e.target.value })}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="paper-credit">{t("credit_hours")}</Label>
                  <Input
                    id="paper-credit"
                    inputMode="decimal"
                    value={draft.form.credit_hours}
                    onChange={(e) => set({ credit_hours: e.target.value })}
                  />
                </div>
              </div>
              {problems.length > 0 ? (
                <ul className="list-disc ps-4 text-sm text-destructive" aria-live="polite">
                  {problems.map((p) => (
                    <li key={p}>{t(p)}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
          <DialogFooter>
            <Button variant="outline" onClick={() => setDraft(null)}>
              {tCommon("cancel")}
            </Button>
            <Button
              onClick={submit}
              disabled={
                problems.length > 0 ||
                create.isPending ||
                update.isPending ||
                (draft?.id === null && draft.subject_id === null)
              }
            >
              {tCommon("save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
