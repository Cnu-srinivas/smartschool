"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Layers, Loader2, Plus, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { AsyncCombobox } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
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
import { Switch } from "@/components/ui/switch";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import type { ClassSectionOption } from "@/features/academics/schemas";
import { Can, usePermission } from "@/lib/permissions";

import { multiClassApi, useMultiClassMutation, useMultiClassStudents } from "../api";
import { canAddSection, type MultiClassStudent } from "../schemas";

export function MultiClassPage() {
  const t = useTranslations("multiClass");
  const table = useDataTableState({ defaultSort: "first_name" });
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [showAll, setShowAll] = useState(false);
  const query = useMultiClassStudents({
    ...table.params,
    class_section_id: classSectionId ?? undefined,
    only_multi_class: !showAll,
  });
  const canEdit = usePermission("multi_class_student", "edit");
  const canDelete = usePermission("multi_class_student", "delete");
  const [managing, setManaging] = useState<MultiClassStudent | null>(null);
  const [adding, setAdding] = useState(false);
  const remove = useMultiClassMutation((id: number) => multiClassApi.remove(id));

  const columns = useMemo<ColumnDef<MultiClassStudent>[]>(
    () => [
      {
        id: "first_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("student"), csv: (r) => `${r.full_name} (${r.admission_no})` },
        cell: ({ row }) => (
          <div>
            <p className="font-medium">{row.original.full_name}</p>
            <p className="text-xs text-muted-foreground">{row.original.admission_no}</p>
          </div>
        ),
      },
      {
        id: "primary",
        header: t("primary_class"),
        meta: { label: t("primary_class"), csv: (r) => r.primary?.class_section_label ?? "" },
        cell: ({ row }) =>
          row.original.primary ? (
            <span>
              {row.original.primary.class_section_label}
              {row.original.primary.roll_no ? (
                <span className="text-xs text-muted-foreground">
                  {" "}
                  · {t("roll", { roll: row.original.primary.roll_no })}
                </span>
              ) : null}
            </span>
          ) : (
            <span className="text-muted-foreground">{t("not_enrolled")}</span>
          ),
      },
      {
        id: "extra",
        header: t("additional_classes"),
        meta: {
          label: t("additional_classes"),
          csv: (r) => r.extra.map((x) => x.class_section_label).join(", "),
        },
        cell: ({ row }) =>
          row.original.extra.length === 0 ? (
            <span className="text-muted-foreground">—</span>
          ) : (
            <div className="flex flex-wrap gap-1">
              {row.original.extra.map((x) => (
                <Badge key={x.id} variant="secondary" className="gap-1">
                  {x.class_section_label}
                  {canDelete ? (
                    <button
                      type="button"
                      className="rounded-sm opacity-70 hover:opacity-100"
                      aria-label={t("remove_named", { label: x.class_section_label })}
                      disabled={remove.isPending}
                      onClick={() =>
                        remove.mutate(x.id, { onSuccess: () => toast.success(t("removed")) })
                      }
                    >
                      <X className="size-3" aria-hidden />
                    </button>
                  ) : null}
                </Badge>
              ))}
            </div>
          ),
      },
    ],
    [t, canDelete, remove],
  );

  return (
    <RequirePermission perm="multi_class_student:view">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Can perm="multi_class_student:add">
            <Button onClick={() => setAdding(true)}>
              <Plus aria-hidden />
              {t("add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        searchPlaceholder={t("search")}
        exportFileName="multi-class-students"
        toolbar={
          <div className="flex flex-wrap items-center gap-3">
            <div className="w-56">
              <ClassSectionPicker
                value={classSectionId}
                onChange={(v) => {
                  setClassSectionId(v);
                  table.resetPage();
                }}
              />
            </div>
            <div className="flex items-center gap-2">
              <Switch
                id="multi-class-all"
                checked={showAll}
                onCheckedChange={(checked) => {
                  setShowAll(checked);
                  table.resetPage();
                }}
              />
              <Label htmlFor="multi-class-all">{t("show_all")}</Label>
            </div>
          </div>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("manage"),
                icon: Layers,
                hidden: !canEdit || !row.primary,
                onSelect: () => setManaging(row),
              },
            ]}
          />
        )}
      />
      <ManageDialog student={managing} onClose={() => setManaging(null)} />
      <AddDialog open={adding} onOpenChange={setAdding} />
    </RequirePermission>
  );
}

/** Replace the additional class-sections of one student (PUT, only the difference is saved). */
function ManageDialog({
  student,
  onClose,
}: {
  student: MultiClassStudent | null;
  onClose: () => void;
}) {
  const t = useTranslations("multiClass");
  const [sections, setSections] = useState<{ id: number; label: string }[]>([]);
  const [picked, setPicked] = useState<{ id: number; label: string } | null>(null);
  const save = useMultiClassMutation((ids: number[]) =>
    multiClassApi.setSections(student?.student_id ?? 0, ids),
  );
  useEffect(() => {
    setSections(
      (student?.extra ?? []).map((x) => ({ id: x.class_section_id, label: x.class_section_label })),
    );
    setPicked(null);
  }, [student]);
  const addable =
    picked !== null &&
    student !== null &&
    student.primary?.class_section_id !== picked.id &&
    !sections.some((s) => s.id === picked.id);

  return (
    <Dialog open={student !== null} onOpenChange={(open) => !open && !save.isPending && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("manage_title", { student: student?.full_name ?? "" })}</DialogTitle>
          <DialogDescription>
            {t("manage_description", { primary: student?.primary?.class_section_label ?? "" })}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          {sections.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("no_additional")}</p>
          ) : (
            <ul className="space-y-1">
              {sections.map((s) => (
                <li
                  key={s.id}
                  className="flex items-center justify-between rounded-md border px-3 py-1.5"
                >
                  <span className="text-sm">{s.label}</span>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={t("remove_named", { label: s.label })}
                    onClick={() => setSections((list) => list.filter((x) => x.id !== s.id))}
                  >
                    <X aria-hidden />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex items-end gap-2">
            <div className="flex-1 space-y-1">
              <Label>{t("add_class")}</Label>
              <AsyncCombobox<ClassSectionOption>
                endpoint="/class-sections"
                params={{ is_active: true }}
                toOption={(cs) => ({ value: cs.id, label: cs.label })}
                value={picked?.id ?? null}
                onChange={(value, option) =>
                  setPicked(
                    typeof value === "number" && option ? { id: value, label: option.label } : null,
                  )
                }
                aria-label={t("add_class")}
                placeholder={t("pick_class")}
              />
            </div>
            <Button
              type="button"
              variant="outline"
              disabled={!addable}
              onClick={() => {
                if (picked) setSections((list) => [...list, picked]);
                setPicked(null);
              }}
            >
              <Plus aria-hidden />
              {t("add_short")}
            </Button>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={save.isPending}>
            {t("cancel")}
          </Button>
          <Button
            disabled={save.isPending}
            onClick={() =>
              save.mutate(
                sections.map((s) => s.id),
                {
                  onSuccess: (result) => {
                    toast.success(t("saved", { added: result.added, removed: result.removed }));
                    onClose();
                  },
                },
              )
            }
          >
            {save.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("save")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Add one additional class-section to any enrolled student (POST). */
function AddDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("multiClass");
  const [student, setStudent] = useState<MultiClassStudent | null>(null);
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const add = useMultiClassMutation((body: { student_id: number; class_section_id: number }) =>
    multiClassApi.add(body),
  );
  useEffect(() => {
    if (open) {
      setStudent(null);
      setClassSectionId(null);
    }
  }, [open]);
  const valid =
    student !== null && classSectionId !== null && canAddSection(student, classSectionId);
  return (
    <Dialog open={open} onOpenChange={(o) => !add.isPending && onOpenChange(o)}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("add_title")}</DialogTitle>
          <DialogDescription>{t("add_description")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1">
            <Label>{t("student")}</Label>
            <AsyncCombobox<MultiClassStudent>
              endpoint="/multi-class-students"
              params={{ only_multi_class: false }}
              toOption={(s) => ({
                value: s.student_id,
                label: `${s.full_name} (${s.admission_no})`,
                description: s.primary?.class_section_label,
              })}
              value={student?.student_id ?? null}
              onChange={async (value) => {
                if (typeof value !== "number") return setStudent(null);
                setStudent(await multiClassApi.get(value));
              }}
              aria-label={t("student")}
              placeholder={t("pick_student")}
            />
            {student?.primary ? (
              <p className="text-xs text-muted-foreground">
                {t("primary_is", { label: student.primary.class_section_label })}
              </p>
            ) : null}
          </div>
          <div className="space-y-1">
            <Label>{t("additional_class")}</Label>
            <ClassSectionPicker value={classSectionId} onChange={setClassSectionId} />
            {student && classSectionId !== null && !canAddSection(student, classSectionId) ? (
              <p className="text-xs text-destructive">{t("already_member")}</p>
            ) : null}
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={add.isPending}>
            {t("cancel")}
          </Button>
          <Button
            disabled={!valid || add.isPending}
            onClick={() =>
              student &&
              classSectionId !== null &&
              add.mutate(
                { student_id: student.student_id, class_section_id: classSectionId },
                {
                  onSuccess: () => {
                    toast.success(t("added"));
                    onOpenChange(false);
                  },
                },
              )
            }
          >
            {add.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("add")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
