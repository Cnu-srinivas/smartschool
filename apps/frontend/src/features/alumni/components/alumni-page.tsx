"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { ImageSlot } from "@/features/certificates/components/image-slot";
import { usePermission } from "@/lib/permissions";

import { alumniApi, useAlumni, useAlumniMutation } from "../api";
import {
  alumniProfileFormSchema,
  profileFormToBody,
  profileToForm,
  type AlumniProfileFormValues,
  type Alumnus,
} from "../schemas";
import { AlumniFilterBar, type AlumniFilterValues } from "./alumni-filters";

export function useAlumniColumns(): ColumnDef<Alumnus>[] {
  const t = useTranslations("alumni");
  return useMemo<ColumnDef<Alumnus>[]>(
    () => [
      { accessorKey: "admission_no", header: t("admission_no"), enableSorting: true },
      {
        id: "name",
        accessorKey: "full_name",
        header: t("name"),
        enableSorting: true,
        enableHiding: false,
      },
      {
        id: "pass_out_year",
        accessorKey: "pass_out_year",
        header: t("pass_out_year"),
        enableSorting: true,
      },
      { accessorKey: "class_section_label", header: t("class") },
      {
        accessorKey: "status",
        header: t("status"),
        meta: { csv: (row) => t(`status_${row.status}`) },
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.status}
            label={t(`status_${row.original.status}`)}
            tone={row.original.status === "alumni" ? "info" : "neutral"}
          />
        ),
      },
      { accessorKey: "contact_email", header: t("email") },
      { accessorKey: "contact_phone", header: t("phone") },
      {
        id: "occupation",
        header: t("occupation"),
        meta: { csv: (row) => row.profile?.occupation ?? "" },
        cell: ({ row }) =>
          [row.original.profile?.occupation, row.original.profile?.organisation]
            .filter(Boolean)
            .join(" · ") || "-",
      },
    ],
    [t],
  );
}

function ProfileDialog({
  alumnus,
  onOpenChange,
}: {
  alumnus: Alumnus | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("alumni");
  const canPhoto = usePermission("alumni", "edit");
  const form = useForm<AlumniProfileFormValues>({
    resolver: zodResolver(alumniProfileFormSchema),
    defaultValues: profileToForm(null),
  });
  useEffect(() => {
    if (alumnus) form.reset(profileToForm(alumnus.profile));
  }, [alumnus, form]);
  const save = useAlumniMutation((body: Record<string, unknown>) =>
    alumniApi.saveProfile(alumnus?.student_id ?? 0, body),
  );
  const photo = useAlumniMutation((file: File | null) =>
    file
      ? alumniApi.uploadPhoto(alumnus?.student_id ?? 0, file)
      : alumniApi.removePhoto(alumnus?.student_id ?? 0),
  );
  const current = photo.data ?? alumnus;
  return (
    <EntityFormDialog
      open={alumnus !== null}
      onOpenChange={onOpenChange}
      title={t("edit_profile_title", { name: alumnus?.full_name ?? "" })}
      description={t("profile_description")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(profileFormToBody(values), {
          onSuccess: () => {
            toast.success(t("profile_saved"));
            onOpenChange(false);
          },
          onError: (error) => {
            applyServerErrors(error, form.setError, [
              "current_email",
              "current_phone",
              "occupation",
              "organisation",
              "address",
              "notes",
            ]);
          },
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="current_email"
          label={t("current_email")}
          type="email"
          dir="ltr"
        />
        <TextField
          control={form.control}
          name="current_phone"
          label={t("current_phone")}
          type="tel"
          dir="ltr"
        />
        <TextField control={form.control} name="occupation" label={t("occupation")} />
        <TextField control={form.control} name="organisation" label={t("organisation")} />
      </div>
      <TextareaField control={form.control} name="address" label={t("address")} rows={2} />
      <TextareaField control={form.control} name="notes" label={t("notes")} rows={2} />
      {canPhoto ? (
        <ImageSlot
          label={t("photo")}
          url={current?.profile?.photo_url ?? null}
          pending={photo.isPending}
          onUpload={(file) =>
            photo.mutate(file, { onSuccess: () => toast.success(t("photo_saved")) })
          }
          onRemove={() => photo.mutate(null)}
        />
      ) : null}
    </EntityFormDialog>
  );
}

export function AlumniPage() {
  const t = useTranslations("alumni");
  const table = useDataTableState({ defaultSort: "name" });
  const [filters, setFilters] = useState<AlumniFilterValues>({});
  const query = useAlumni({ ...table.params, ...filters });
  const canAdd = usePermission("alumni", "add");
  const canEdit = usePermission("alumni", "edit");
  const canDelete = usePermission("alumni", "delete");
  const columns = useAlumniColumns();
  const [editing, setEditing] = useState<Alumnus | null>(null);
  const [deleting, setDeleting] = useState<Alumnus | null>(null);
  const remove = useAlumniMutation((studentId: number) => alumniApi.deleteProfile(studentId));

  return (
    <RequirePermission perm="alumni:view">
      <PageHeader title={t("alumni_title")} description={t("alumni_description")} />
      <DataTable
        label={t("alumni_title")}
        columns={columns}
        data={query.data}
        state={table}
        getRowId={(row) => String(row.student_id)}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="alumni"
        searchPlaceholder={t("search_alumni")}
        toolbar={
          <AlumniFilterBar
            value={filters}
            onChange={(next) => {
              setFilters(next);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("edit_profile"),
                icon: Pencil,
                hidden: !(canAdd || canEdit),
                onSelect: () => setEditing(row),
              },
              {
                label: t("delete_profile"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete || row.profile === null,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <ProfileDialog alumnus={editing} onOpenChange={(open) => !open && setEditing(null)} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => !value && setDeleting(null)}
        title={t("delete_profile_title", { name: deleting?.full_name ?? "" })}
        description={t("delete_profile_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.student_id, {
            onSuccess: () => {
              toast.success(t("profile_deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </RequirePermission>
  );
}
