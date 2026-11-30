"use client";

import { FileText, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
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
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { useCan } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { downloadPdf, useExamStudents, useTemplateMutations, useTemplates } from "../api";
import type { PrintTemplate, PrintTemplateInput, TemplateKind } from "../schemas";
import { useExamPicker } from "./exam-picker";

const PERMS = {
  admit_card: { design: "design_admit_card", print: "print_admit_card" },
  marksheet: { design: "design_marksheet", print: "print_marksheet" },
} as const;

const TOGGLES = [
  "show_logo",
  "show_rank",
  "show_grade",
  "show_division",
  "show_teacher_remark",
] as const;
const TEXTS = [
  "heading",
  "subheading",
  "signature_left",
  "signature_middle",
  "signature_right",
] as const;

function emptyTemplate(kind: TemplateKind): PrintTemplateInput {
  return {
    kind,
    name: "",
    heading: null,
    subheading: null,
    footer_text: null,
    signature_left: null,
    signature_middle: null,
    signature_right: null,
    show_logo: true,
    show_rank: true,
    show_grade: true,
    show_division: false,
    show_teacher_remark: true,
    is_default: false,
  };
}

/** Admit card / marksheet design templates. */
export function PrintTemplatesPage({ kind }: { kind: TemplateKind }) {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const can = useCan();
  const design = PERMS[kind].design;
  const templates = useTemplates(kind);
  const { save, remove } = useTemplateMutations();
  const [editing, setEditing] = useState<{ id: number | null; form: PrintTemplateInput } | null>(
    null,
  );
  const [deleting, setDeleting] = useState<PrintTemplate | null>(null);

  const set = (patch: Partial<PrintTemplateInput>) =>
    setEditing((e) => (e ? { ...e, form: { ...e.form, ...patch } } : e));
  const submit = () => {
    if (!editing) return;
    const { kind: _kind, ...rest } = editing.form;
    const body = editing.id === null ? editing.form : (rest as PrintTemplateInput);
    save.mutate(
      { id: editing.id, body },
      {
        onSuccess: () => {
          toast.success(t("template_saved"));
          setEditing(null);
        },
      },
    );
  };

  return (
    <RequirePermission perm={`${design}:view`}>
      <PageHeader
        title={t(`${kind}_design_title`)}
        description={t("design_description")}
        actions={
          can(`${design}:add`) ? (
            <Button onClick={() => setEditing({ id: null, form: emptyTemplate(kind) })}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_template")}
            </Button>
          ) : null
        }
      />
      {templates.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : templates.error ? (
        <ErrorState error={templates.error} onRetry={() => void templates.refetch()} />
      ) : templates.data.length === 0 ? (
        <EmptyState title={t("no_templates")} description={t("no_templates_hint")} />
      ) : (
        <div className="rounded-lg border">
          <Table aria-label={t(`${kind}_design_title`)}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("name")}</TableHead>
                <TableHead>{t("heading")}</TableHead>
                <TableHead>{t("default")}</TableHead>
                <TableHead className="w-24" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {templates.data.map((tpl) => (
                <TableRow key={tpl.id}>
                  <TableCell className="font-medium">{tpl.name}</TableCell>
                  <TableCell>{tpl.heading ?? "-"}</TableCell>
                  <TableCell>
                    {tpl.is_default ? <StatusBadge status="current" label={t("default")} /> : null}
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1">
                      {can(`${design}:edit`) ? (
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("edit")}
                          onClick={() => {
                            const { id, ...form } = tpl;
                            setEditing({ id, form });
                          }}
                        >
                          <Pencil aria-hidden />
                        </Button>
                      ) : null}
                      {can(`${design}:delete`) ? (
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("delete")}
                          onClick={() => setDeleting(tpl)}
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      ) : null}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{editing?.id ? t("edit_template") : t("add_template")}</DialogTitle>
          </DialogHeader>
          {editing ? (
            <div className="grid gap-3">
              <div className="grid gap-1">
                <Label htmlFor="tpl-name">{t("name")}</Label>
                <Input
                  id="tpl-name"
                  maxLength={100}
                  value={editing.form.name}
                  onChange={(e) => set({ name: e.target.value })}
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                {TEXTS.map((field) => (
                  <div key={field} className="grid gap-1">
                    <Label htmlFor={`tpl-${field}`}>{t(field)}</Label>
                    <Input
                      id={`tpl-${field}`}
                      maxLength={field.startsWith("signature") ? 100 : 200}
                      value={editing.form[field] ?? ""}
                      onChange={(e) => set({ [field]: e.target.value || null })}
                    />
                  </div>
                ))}
              </div>
              <div className="grid gap-1">
                <Label htmlFor="tpl-footer">{t("footer_text")}</Label>
                <Textarea
                  id="tpl-footer"
                  maxLength={2000}
                  value={editing.form.footer_text ?? ""}
                  onChange={(e) => set({ footer_text: e.target.value || null })}
                />
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {[...TOGGLES, "is_default" as const].map((field) => (
                  <label key={field} className="flex items-center gap-2 text-sm">
                    <Switch
                      checked={editing.form[field]}
                      onCheckedChange={(v) => set({ [field]: v })}
                    />
                    {t(field)}
                  </label>
                ))}
              </div>
            </div>
          ) : null}
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditing(null)}>
              {tCommon("cancel")}
            </Button>
            <Button disabled={!editing?.form.name.trim() || save.isPending} onClick={submit}>
              {tCommon("save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_template_title", { name: deleting.name })}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("template_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

/** Print admit cards / marksheets (PDF) for a class-section or one student. */
export function PrintPage({ kind }: { kind: TemplateKind }) {
  const t = useTranslations("exams");
  const can = useCan();
  const { pickers, selection } = useExamPicker({ publishedOnly: false });
  const templates = useTemplates(kind);
  const canSeeTemplates = can(`${PERMS[kind].design}:view`);
  const [templateId, setTemplateId] = useState<number | null>(null);
  const students = useExamStudents(selection.exam?.id ?? 0, selection.classSectionId);
  const [pending, setPending] = useState(false);
  const path = selection.exam
    ? `/exams/${selection.exam.id}/${kind === "admit_card" ? "admit-cards" : "marksheets"}.pdf`
    : null;

  const print = (examStudentId?: number) => {
    if (!path || selection.classSectionId === null) return;
    setPending(true);
    downloadPdf(path, {
      class_section_id: selection.classSectionId,
      exam_student_id: examStudentId,
      template_id: templateId ?? undefined,
    })
      .catch(() => toast.error(t("download_failed")))
      .finally(() => setPending(false));
  };

  return (
    <RequirePermission perm={`${PERMS[kind].print}:view`}>
      <PageHeader title={t(`${kind}_print_title`)} description={t("print_description")} />
      {pickers}
      {canSeeTemplates ? (
        <div className="mb-4">
          <OptionSelect
            label={t("template")}
            allowEmpty
            emptyLabel={t("default_template")}
            options={templates.data?.map((tpl) => ({ id: tpl.id, label: tpl.name }))}
            value={templateId}
            onChange={setTemplateId}
          />
        </div>
      ) : null}
      {!selection.exam || selection.classSectionId === null ? (
        <EmptyState title={t("pick_exam")} />
      ) : (
        <div className="flex flex-col gap-3">
          <div>
            <Button disabled={pending} onClick={() => print()}>
              <FileText data-icon="inline-start" aria-hidden />
              {t("print_all")}
            </Button>
          </div>
          {students.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : students.error ? (
            <ErrorState error={students.error} onRetry={() => void students.refetch()} />
          ) : students.data.length === 0 ? (
            <EmptyState title={t("no_exam_students")} />
          ) : (
            <div className="rounded-lg border">
              <Table aria-label={t("tab_students")}>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("roll_no")}</TableHead>
                    <TableHead>{t("student")}</TableHead>
                    <TableHead className="w-24" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {students.data.map((s) => (
                    <TableRow key={s.id}>
                      <TableCell>{s.roll_no ?? "-"}</TableCell>
                      <TableCell>
                        {s.full_name}{" "}
                        <span className="text-xs text-muted-foreground">{s.admission_no}</span>
                      </TableCell>
                      <TableCell>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={pending}
                          onClick={() => print(s.id)}
                        >
                          {t("print")}
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </div>
      )}
    </RequirePermission>
  );
}
