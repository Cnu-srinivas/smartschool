"use client";

import { ArrowRight, Eye, EyeOff, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Can, usePermission } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import {
  useConsolidated,
  useExamClassSections,
  useExamGroup,
  useExamMutations,
  useExams,
  useLinks,
  useSaveLinks,
} from "../api";
import type { Exam, ExamGroup, ExamInput } from "../schemas";
import { GroupFormDialog } from "./exam-groups-page";
import { ResultStatusBadge } from "./result-status-badge";

export function ExamGroupPage({ groupId }: { groupId: number }) {
  const t = useTranslations("exams");
  const group = useExamGroup(groupId);
  const [editingGroup, setEditingGroup] = useState(false);

  return (
    <RequirePermission perm="exam_group:view">
      {group.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : group.error ? (
        <ErrorState error={group.error} onRetry={() => void group.refetch()} />
      ) : (
        <>
          <PageHeader
            title={group.data.name}
            description={`${t(`type_${group.data.exam_type}`)} · ${group.data.grading_scale_name ?? t("no_scale")} · ${t(`rank_${group.data.rank_method}`)}`}
            actions={
              <Can perm="exam_group:edit">
                <Button variant="outline" onClick={() => setEditingGroup(true)}>
                  <Pencil data-icon="inline-start" aria-hidden />
                  {t("edit_group")}
                </Button>
              </Can>
            }
          />
          <div className="flex flex-col gap-6">
            <ExamsCard group={group.data} />
            <LinksCard group={group.data} />
          </div>
          <GroupFormDialog
            group={editingGroup ? group.data : null}
            onClose={() => setEditingGroup(false)}
          />
        </>
      )}
    </RequirePermission>
  );
}

const EMPTY_EXAM: ExamInput = {
  name: "",
  description: null,
  overall_pass_percent: null,
  use_exam_roll_no: false,
  is_active: true,
};

function ExamsCard({ group }: { group: ExamGroup }) {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const exams = useExams({ exam_group_id: group.id, page: 1, size: 100 });
  const { save, remove, publish } = useExamMutations();
  const canEdit = usePermission("exam", "edit");
  const canDelete = usePermission("exam", "delete");
  const canPublish = usePermission("exam_publish", "edit");
  const [editing, setEditing] = useState<{ id: number | null; form: ExamInput } | null>(null);
  const [deleting, setDeleting] = useState<Exam | null>(null);

  const passRequired = group.exam_type === "average";
  const valid =
    editing !== null &&
    editing.form.name.trim() !== "" &&
    (!passRequired || Boolean(editing.form.overall_pass_percent));

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("exams")}</CardTitle>
        <CardAction>
          <Can perm="exam:add">
            <Button size="sm" onClick={() => setEditing({ id: null, form: EMPTY_EXAM })}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_exam")}
            </Button>
          </Can>
        </CardAction>
      </CardHeader>
      <CardContent>
        {exams.isPending ? (
          <Skeleton className="h-24 w-full" />
        ) : exams.error ? (
          <ErrorState error={exams.error} onRetry={() => void exams.refetch()} />
        ) : exams.data.items.length === 0 ? (
          <EmptyState title={t("no_exams")} description={t("no_exams_hint")} />
        ) : (
          <Table aria-label={t("exams")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("name")}</TableHead>
                <TableHead>{t("papers")}</TableHead>
                <TableHead>{t("students")}</TableHead>
                <TableHead>{t("status")}</TableHead>
                <TableHead className="w-48" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {exams.data.items.map((exam) => (
                <TableRow key={exam.id}>
                  <TableCell>
                    <Link
                      className="font-medium hover:underline"
                      href={`/admin/exams/groups/${group.id}/exams/${exam.id}`}
                    >
                      {exam.name}
                    </Link>
                  </TableCell>
                  <TableCell>{exam.subject_count}</TableCell>
                  <TableCell>{exam.student_count}</TableCell>
                  <TableCell>
                    <StatusBadge status={exam.is_published ? "published" : "draft"} />
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1">
                      {canPublish ? (
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={exam.is_published ? t("unpublish") : t("publish")}
                          title={exam.is_published ? t("unpublish") : t("publish")}
                          onClick={() =>
                            publish.mutate(
                              { id: exam.id, publish: !exam.is_published },
                              {
                                onSuccess: (e) =>
                                  toast.success(e.is_published ? t("published") : t("unpublished")),
                              },
                            )
                          }
                        >
                          {exam.is_published ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
                        </Button>
                      ) : null}
                      {canEdit ? (
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("edit")}
                          onClick={() =>
                            setEditing({
                              id: exam.id,
                              form: {
                                name: exam.name,
                                description: exam.description,
                                overall_pass_percent: exam.overall_pass_percent,
                                use_exam_roll_no: exam.use_exam_roll_no,
                                is_active: exam.is_active,
                              },
                            })
                          }
                        >
                          <Pencil aria-hidden />
                        </Button>
                      ) : null}
                      {canDelete ? (
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("delete")}
                          disabled={exam.is_published}
                          onClick={() => setDeleting(exam)}
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      ) : null}
                      <Button size="icon-sm" variant="ghost" aria-label={t("open")} asChild>
                        <Link href={`/admin/exams/groups/${group.id}/exams/${exam.id}`}>
                          <ArrowRight className="rtl:rotate-180" aria-hidden />
                        </Link>
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing?.id ? t("edit_exam") : t("add_exam")}</DialogTitle>
          </DialogHeader>
          {editing ? (
            <div className="grid gap-3">
              <div className="grid gap-1">
                <Label htmlFor="exam-name">{t("name")}</Label>
                <Input
                  id="exam-name"
                  value={editing.form.name}
                  maxLength={100}
                  onChange={(e) =>
                    setEditing({ ...editing, form: { ...editing.form, name: e.target.value } })
                  }
                />
              </div>
              <div className="grid gap-1">
                <Label htmlFor="exam-pass">
                  {t("overall_pass_percent")}
                  {passRequired ? " *" : ""}
                </Label>
                <Input
                  id="exam-pass"
                  inputMode="decimal"
                  className="w-32"
                  value={editing.form.overall_pass_percent ?? ""}
                  onChange={(e) =>
                    setEditing({
                      ...editing,
                      form: { ...editing.form, overall_pass_percent: e.target.value || null },
                    })
                  }
                />
                <p className="text-xs text-muted-foreground">{t("overall_pass_hint")}</p>
              </div>
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={editing.form.use_exam_roll_no}
                  onCheckedChange={(v) =>
                    setEditing({ ...editing, form: { ...editing.form, use_exam_roll_no: v } })
                  }
                />
                {t("use_exam_roll_no")}
              </label>
            </div>
          ) : null}
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditing(null)}>
              {tCommon("cancel")}
            </Button>
            <Button
              disabled={!valid || save.isPending}
              onClick={() =>
                editing &&
                save.mutate(
                  {
                    id: editing.id,
                    body:
                      editing.id === null
                        ? { ...editing.form, exam_group_id: group.id }
                        : editing.form,
                  },
                  {
                    onSuccess: () => {
                      toast.success(t("exam_saved"));
                      setEditing(null);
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
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_exam_title", { name: deleting.name })}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("exam_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </Card>
  );
}

function LinksCard({ group }: { group: ExamGroup }) {
  const t = useTranslations("exams");
  const exams = useExams({ exam_group_id: group.id, page: 1, size: 100 });
  const links = useLinks(group.id);
  const saveLinks = useSaveLinks(group.id);
  const canEdit = usePermission("link_exam", "edit");
  const canView = usePermission("link_exam", "view");
  const sections = useExamClassSections();
  const [weights, setWeights] = useState<Record<number, string>>({});
  const [cs, setCs] = useState<number | null>(null);
  const consolidated = useConsolidated(group.id, links.data && links.data.length > 0 ? cs : null);

  useEffect(() => {
    if (links.data) setWeights(Object.fromEntries(links.data.map((l) => [l.exam_id, l.weightage])));
  }, [links.data]);

  const chosen = Object.entries(weights).filter(([, w]) => w.trim() !== "");
  const total = chosen.reduce((sum, [, w]) => sum + Math.round(Number(w) * 100), 0) / 100;
  const valid = chosen.length === 0 || (chosen.length >= 2 && total === 100);

  if (!canView) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("links_title")}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <p className="text-sm text-muted-foreground">{t("links_hint")}</p>
        {exams.data && exams.data.items.length > 0 ? (
          <div className="flex flex-wrap items-end gap-3">
            {exams.data.items.map((exam) => (
              <div key={exam.id} className="grid gap-1">
                <Label htmlFor={`w-${exam.id}`}>{exam.name}</Label>
                <Input
                  id={`w-${exam.id}`}
                  className="w-28"
                  inputMode="decimal"
                  placeholder="%"
                  disabled={!canEdit}
                  value={weights[exam.id] ?? ""}
                  onChange={(e) => setWeights({ ...weights, [exam.id]: e.target.value })}
                />
              </div>
            ))}
            <span
              className={
                total === 100 || chosen.length === 0 ? "text-sm" : "text-sm text-destructive"
              }
              aria-live="polite"
            >
              {t("weight_total", { total })}
            </span>
            {canEdit ? (
              <Button
                disabled={!valid || saveLinks.isPending}
                onClick={() =>
                  saveLinks.mutate(
                    chosen.map(([id, w]) => ({ exam_id: Number(id), weightage: w.trim() })),
                    { onSuccess: () => toast.success(t("links_saved")) },
                  )
                }
              >
                {t("save_links")}
              </Button>
            ) : null}
          </div>
        ) : (
          <EmptyState title={t("no_exams")} />
        )}
        {links.data && links.data.length > 0 ? (
          <div className="flex flex-col gap-3">
            <OptionSelect
              label={t("class_section")}
              options={sections.data}
              value={cs}
              onChange={setCs}
            />
            {cs === null ? null : consolidated.isPending ? (
              <Skeleton className="h-24 w-full" />
            ) : consolidated.error ? (
              <ErrorState error={consolidated.error} onRetry={() => void consolidated.refetch()} />
            ) : consolidated.data.rows.length === 0 ? (
              <EmptyState title={t("no_results")} />
            ) : (
              <div className="overflow-x-auto rounded-lg border">
                <Table aria-label={t("consolidated_title")}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("rank")}</TableHead>
                      <TableHead>{t("student")}</TableHead>
                      {consolidated.data.links.map((l) => (
                        <TableHead key={l.exam_id} className="text-end">
                          {l.exam_name} ({l.weightage}%)
                        </TableHead>
                      ))}
                      <TableHead className="text-end">{t("percentage")}</TableHead>
                      {group.exam_type === "gpa" ? (
                        <TableHead className="text-end">{t("gpa")}</TableHead>
                      ) : null}
                      <TableHead>{t("grade")}</TableHead>
                      <TableHead>{t("result")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {consolidated.data.rows.map((row) => (
                      <TableRow key={row.enrollment_id}>
                        <TableCell>{row.rank ?? "-"}</TableCell>
                        <TableCell>{row.full_name}</TableCell>
                        {row.components.map((c) => (
                          <TableCell key={c.exam_id} className="text-end">
                            {c.percentage ?? "-"}
                          </TableCell>
                        ))}
                        <TableCell className="text-end">{row.percentage ?? "-"}</TableCell>
                        {group.exam_type === "gpa" ? (
                          <TableCell className="text-end">{row.gpa ?? "-"}</TableCell>
                        ) : null}
                        <TableCell>{row.grade ?? "-"}</TableCell>
                        <TableCell>
                          <ResultStatusBadge status={row.status} />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
