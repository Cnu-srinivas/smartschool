"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { academicsApi, useAcademicsMutation, useClassTeachers } from "../api";
import { classTeacherFormSchema, type ClassTeacher, type ClassTeacherFormValues } from "../schemas";
import { ClassSectionField, ClassSectionPicker, StaffField, StaffPicker } from "./pickers";

export function ClassTeachersPage() {
  const t = useTranslations("academics");
  const table = useDataTableState();
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [staffId, setStaffId] = useState<number | null>(null);
  const query = useClassTeachers({
    ...table.params,
    class_section_id: classSectionId ?? undefined,
    staff_id: staffId ?? undefined,
  });
  const canDelete = usePermission("class_teacher", "delete");
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<ClassTeacher | null>(null);
  const create = useAcademicsMutation(academicsApi.createTeacher);
  const remove = useAcademicsMutation(academicsApi.deleteTeacher);
  const form = useForm<ClassTeacherFormValues>({ resolver: zodResolver(classTeacherFormSchema) });

  useEffect(() => {
    if (adding) form.reset({ class_section_id: classSectionId ?? undefined, staff_id: undefined });
  }, [adding, classSectionId, form]);

  const columns = useMemo<ColumnDef<ClassTeacher>[]>(
    () => [
      {
        id: "class_section",
        header: t("class_section"),
        enableHiding: false,
        meta: { label: t("class_section"), csv: (r) => r.class_section.label },
        cell: ({ row }) => row.original.class_section.label,
      },
      {
        id: "teacher",
        header: t("teacher"),
        meta: { label: t("teacher"), csv: (r) => r.staff.full_name },
        cell: ({ row }) => (
          <span>
            {row.original.staff.full_name}{" "}
            <span className="text-muted-foreground">({row.original.staff.employee_id})</span>
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="class_teacher:view">
      <PageHeader
        title={t("class_teachers")}
        description={t("class_teachers_description")}
        actions={
          <Can perm="class_teacher:add">
            <Button onClick={() => setAdding(true)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("assign_teacher")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("class_teachers")}
        columns={columns}
        data={query.data}
        state={table}
        searchable={false}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="class-teachers"
        toolbar={
          <>
            <div className="w-full sm:w-56">
              <ClassSectionPicker
                value={classSectionId}
                onChange={(v) => {
                  setClassSectionId(v);
                  table.resetPage();
                }}
                placeholder={t("all_class_sections")}
              />
            </div>
            <div className="w-full sm:w-56">
              <StaffPicker
                value={staffId}
                onChange={(v) => {
                  setStaffId(v);
                  table.resetPage();
                }}
                placeholder={t("all_teachers")}
              />
            </div>
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("unassign"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setRemoving(row),
                hidden: !canDelete,
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={adding}
        onOpenChange={setAdding}
        title={t("assign_teacher")}
        form={form}
        pending={create.isPending}
        onSubmit={(body) =>
          create.mutate(body, {
            onSuccess: () => {
              toast.success(t("saved"));
              setAdding(false);
            },
            onError: (e) => applyServerErrors(e, form.setError, ["class_section_id", "staff_id"]),
          })
        }
      >
        <ClassSectionField
          control={form.control}
          name="class_section_id"
          label={t("class_section")}
          required
        />
        <StaffField control={form.control} name="staff_id" label={t("teacher")} required />
      </EntityFormDialog>
      {removing ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setRemoving(null)}
          title={t("unassign_title", {
            name: removing.staff.full_name,
            class: removing.class_section.label,
          })}
          confirmLabel={t("unassign")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(removing.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setRemoving(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
