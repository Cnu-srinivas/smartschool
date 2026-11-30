"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import {
  EntityFormDialog,
  SelectField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Can, usePermission } from "@/lib/permissions";

import { academicsApi, useAcademicsMutation, useSubjects } from "../api";
import {
  subjectFormSchema,
  type Subject,
  type SubjectFormValues,
  type SubjectType,
} from "../schemas";

const EMPTY: SubjectFormValues = { name: "", code: "", type: "theory", is_active: true };

export function SubjectsPage() {
  const t = useTranslations("academics");
  const tc = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const [type, setType] = useState<SubjectType | "all">("all");
  const query = useSubjects({ ...table.params, type: type === "all" ? undefined : type });
  const canEdit = usePermission("subject", "edit");
  const canDelete = usePermission("subject", "delete");
  const [editing, setEditing] = useState<Subject | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Subject | null>(null);
  const save = useAcademicsMutation((v: { id?: number; body: SubjectFormValues }) => {
    const body = { ...v.body, code: v.body.code || null };
    return v.id ? academicsApi.updateSubject(v.id, body) : academicsApi.createSubject(body);
  });
  const remove = useAcademicsMutation(academicsApi.deleteSubject);
  const form = useForm<SubjectFormValues>({
    resolver: zodResolver(subjectFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (editing === undefined) return;
    form.reset(
      editing
        ? {
            name: editing.name,
            code: editing.code ?? "",
            type: editing.type,
            is_active: editing.is_active,
          }
        : EMPTY,
    );
  }, [editing, form]);

  const typeLabel = (value: SubjectType) => (value === "theory" ? t("theory") : t("practical"));
  const columns = useMemo<ColumnDef<Subject>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "code", header: t("code"), enableSorting: true },
      {
        accessorKey: "type",
        header: t("type"),
        enableSorting: true,
        meta: { csv: (r) => (r.type === "theory" ? t("theory") : t("practical")) },
        cell: ({ row }) => (row.original.type === "theory" ? t("theory") : t("practical")),
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (r) => (r.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="subject:view">
      <PageHeader
        title={t("subjects")}
        description={t("subjects_description")}
        actions={
          <Can perm="subject:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_subject")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("subjects")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="subjects"
        toolbar={
          <Select
            value={type}
            onValueChange={(v) => {
              setType(v as SubjectType | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-40" aria-label={t("type")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_types")}</SelectItem>
              <SelectItem value="theory">{typeLabel("theory")}</SelectItem>
              <SelectItem value="practical">{typeLabel("practical")}</SelectItem>
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tc("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !canEdit,
              },
              {
                label: tc("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !canDelete,
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(open) => !open && setEditing(undefined)}
        title={editing ? t("edit_subject") : t("add_subject")}
        form={form}
        pending={save.isPending}
        onSubmit={(body) =>
          save.mutate(
            { id: editing?.id, body },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setEditing(undefined);
              },
              onError: (e) => applyServerErrors(e, form.setError, ["name", "code"]),
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
        <TextField control={form.control} name="code" label={t("code")} />
        <SelectField
          control={form.control}
          name="type"
          label={t("type")}
          options={[
            { value: "theory", label: typeLabel("theory") },
            { value: "practical", label: typeLabel("practical") },
          ]}
        />
        <SwitchField control={form.control} name="is_active" label={t("active")} />
      </EntityFormDialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("delete_in_use_hint")}
          confirmLabel={tc("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
