"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Ban, Eye, Plus, Settings2, Trash2, Upload, UserCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import {
  EntityFormDialog,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { PermissionKey } from "@/config/resources";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import { Can, usePermission } from "@/lib/permissions";

import {
  studentsApi,
  useLookupOptions,
  useStudentMutation,
  useStudentSettings,
  useStudents,
} from "../api";
import {
  GENDERS,
  disableFormSchema,
  settingsFormSchema,
  type DisableFormValues,
  type Gender,
  type SettingsFormValues,
  type StudentListItem,
  type StudentStatusFilter,
} from "../schemas";

export type StudentsPageMode = "list" | "disabled" | "bulk";

const PAGE_PERM: Record<StudentsPageMode, PermissionKey> = {
  list: "student:view",
  disabled: "disable_student:view",
  bulk: "student:delete",
};

function initials(name: string): string {
  return name
    .split(" ")
    .slice(0, 2)
    .map((p) => p[0] ?? "")
    .join("")
    .toUpperCase();
}

/** Admission-number settings (general_setting:edit). */
function AdmissionSettingsDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const t = useTranslations("students");
  const settings = useStudentSettings(open);
  const save = useStudentMutation(studentsApi.updateSettings);
  const form = useForm<SettingsFormValues>({ resolver: zodResolver(settingsFormSchema) });
  useEffect(() => {
    if (open && settings.data) form.reset({ ...settings.data });
  }, [open, settings.data, form]);
  return (
    <EntityFormDialog
      open={open && Boolean(settings.data)}
      onOpenChange={onOpenChange}
      title={t("admission_no_settings")}
      description={t("admission_no_settings_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(t("saved"));
            onOpenChange(false);
          },
        })
      }
    >
      <SwitchField control={form.control} name="auto_admission_no" label={t("auto_admission_no")} />
      <TextField
        control={form.control}
        name="admission_no_prefix"
        label={t("admission_no_prefix")}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <NumberField
          control={form.control}
          name="admission_no_digits"
          label={t("admission_no_digits")}
          min={1}
          max={12}
        />
        <NumberField
          control={form.control}
          name="admission_no_next"
          label={t("admission_no_next")}
          min={1}
        />
      </div>
    </EntityFormDialog>
  );
}

export function DisableDialog({
  open,
  onOpenChange,
  title,
  pending,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  pending: boolean;
  onSubmit: (values: DisableFormValues) => void;
}) {
  const t = useTranslations("students");
  const reasons = useLookupOptions("disable-reasons", open);
  const form = useForm<DisableFormValues>({
    resolver: zodResolver(disableFormSchema),
    defaultValues: { disable_reason_id: null, note: "" },
  });
  useEffect(() => {
    if (open) form.reset({ disable_reason_id: null, note: "" });
  }, [open, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      form={form}
      pending={pending}
      submitLabel={t("disable")}
      onSubmit={onSubmit}
    >
      <SelectField
        control={form.control}
        name="disable_reason_id"
        label={t("disable_reason")}
        options={reasons.data ?? []}
        numeric
        placeholder={t("pick_reason")}
      />
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

export function StudentsPage({ mode = "list" }: { mode?: StudentsPageMode }) {
  const t = useTranslations("students");
  const tStatus = useTranslations("status");
  const router = useRouter();
  const table = useDataTableState({
    defaultSort: mode === "disabled" ? "-disabled_at" : "first_name",
  });
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [categoryId, setCategoryId] = useState<string>("all");
  const [houseId, setHouseId] = useState<string>("all");
  const [gender, setGender] = useState<Gender | "all">("all");
  const [status, setStatus] = useState<StudentStatusFilter>(
    mode === "disabled" ? "disabled" : mode === "bulk" ? "all" : "active",
  );
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [dialog, setDialog] = useState<"settings" | "bulk-disable" | "bulk-delete" | null>(null);
  const [enabling, setEnabling] = useState<StudentListItem | null>(null);
  const categories = useLookupOptions("student-categories");
  const houses = useLookupOptions("student-houses");
  const query = useStudents({
    ...table.params,
    status,
    class_section_id: classSectionId ?? undefined,
    category_id: categoryId === "all" ? undefined : Number(categoryId),
    house_id: houseId === "all" ? undefined : Number(houseId),
    gender: gender === "all" ? undefined : gender,
  });
  const canDisable = usePermission("disable_student", "edit");
  const canDelete = usePermission("student", "delete");
  const canView = usePermission("student", "view");
  const selectable = mode === "bulk" ? canDelete : canDisable || canDelete;
  const bulkDisable = useStudentMutation(studentsApi.bulkDisable);
  const bulkDelete = useStudentMutation(studentsApi.bulkDelete);
  const enable = useStudentMutation(studentsApi.enable);

  const items = query.data?.items;
  const pageIds = useMemo(() => (items ?? []).map((s) => s.id), [items]);
  const allOnPage = pageIds.length > 0 && pageIds.every((id) => selected.has(id));

  const columns = useMemo<ColumnDef<StudentListItem>[]>(() => {
    const cols: ColumnDef<StudentListItem>[] = [];
    if (selectable) {
      cols.push({
        id: "select",
        enableHiding: false,
        meta: { headerClassName: "w-10" },
        header: () => (
          <Checkbox
            aria-label={t("select_page")}
            checked={allOnPage}
            onCheckedChange={(on) =>
              setSelected((prev) => {
                const next = new Set(prev);
                pageIds.forEach((id) => (on === true ? next.add(id) : next.delete(id)));
                return next;
              })
            }
          />
        ),
        cell: ({ row }) => (
          <Checkbox
            aria-label={t("select_student", { name: row.original.full_name })}
            checked={selected.has(row.original.id)}
            onCheckedChange={(on) =>
              setSelected((prev) => {
                const next = new Set(prev);
                if (on === true) next.add(row.original.id);
                else next.delete(row.original.id);
                return next;
              })
            }
          />
        ),
      });
    }
    cols.push(
      { accessorKey: "admission_no", header: t("admission_no"), enableSorting: true },
      {
        accessorKey: "first_name",
        header: t("name"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("name"), csv: (r) => r.full_name },
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <Avatar className="size-8">
              {row.original.photo_url ? <AvatarImage src={row.original.photo_url} alt="" /> : null}
              <AvatarFallback>{initials(row.original.full_name)}</AvatarFallback>
            </Avatar>
            {canView ? (
              <Link
                href={`/admin/students/${row.original.id}`}
                className="font-medium hover:underline"
              >
                {row.original.full_name}
              </Link>
            ) : (
              <span className="font-medium">{row.original.full_name}</span>
            )}
          </div>
        ),
      },
      {
        id: "class_section",
        header: t("class_section"),
        meta: { label: t("class_section"), csv: (r) => r.class_section_label ?? "" },
        cell: ({ row }) =>
          row.original.class_section_label ?? <span className="text-muted-foreground">—</span>,
      },
      { accessorKey: "roll_no", header: t("roll_no"), enableSorting: true },
      {
        accessorKey: "gender",
        header: t("gender"),
        meta: { csv: (r) => (r.gender ? t(`gender_${r.gender}`) : "") },
        cell: ({ row }) => (row.original.gender ? t(`gender_${row.original.gender}`) : ""),
      },
      { accessorKey: "guardian_name", header: t("guardian") },
      { accessorKey: "guardian_phone", header: t("guardian_phone") },
      { accessorKey: "category", header: t("category") },
    );
    if (mode === "disabled") {
      cols.push({ accessorKey: "disable_reason", header: t("disable_reason") });
    } else {
      cols.push({
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (r) => (r.is_active ? tStatus("active") : tStatus("disabled")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "disabled"} />,
      });
    }
    return cols;
  }, [t, tStatus, selectable, selected, allOnPage, pageIds, canView, mode]);

  const selectedIds = [...selected];
  const clearSelection = () => setSelected(new Set());
  const titleKey =
    mode === "disabled" ? "disabled_students" : mode === "bulk" ? "bulk_delete" : "student_details";

  const toolbar = (
    <>
      <div className="w-full sm:w-52">
        <ClassSectionPicker
          value={classSectionId}
          onChange={(v) => {
            setClassSectionId(v);
            table.resetPage();
          }}
          placeholder={t("all_classes")}
        />
      </div>
      <Select value={categoryId} onValueChange={(v) => (setCategoryId(v), table.resetPage())}>
        <SelectTrigger className="w-full sm:w-40" aria-label={t("category")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_categories")}</SelectItem>
          {(categories.data ?? []).map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select value={houseId} onValueChange={(v) => (setHouseId(v), table.resetPage())}>
        <SelectTrigger className="w-full sm:w-36" aria-label={t("house")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_houses")}</SelectItem>
          {(houses.data ?? []).map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={gender}
        onValueChange={(v) => (setGender(v as Gender | "all"), table.resetPage())}
      >
        <SelectTrigger className="w-full sm:w-32" aria-label={t("gender")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_genders")}</SelectItem>
          {GENDERS.map((g) => (
            <SelectItem key={g} value={g}>
              {t(`gender_${g}`)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {mode !== "disabled" ? (
        <Select
          value={status}
          onValueChange={(v) => (setStatus(v as StudentStatusFilter), table.resetPage())}
        >
          <SelectTrigger className="w-full sm:w-32" aria-label={t("status")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="active">{tStatus("active")}</SelectItem>
            <SelectItem value="disabled">{tStatus("disabled")}</SelectItem>
            <SelectItem value="all">{t("all_statuses")}</SelectItem>
          </SelectContent>
        </Select>
      ) : null}
    </>
  );

  return (
    <RequirePermission perm={PAGE_PERM[mode]}>
      <PageHeader
        title={t(titleKey)}
        description={t(`${titleKey}_description`)}
        actions={
          mode === "list" ? (
            <>
              <Can perm="general_setting:edit">
                <Button variant="outline" onClick={() => setDialog("settings")}>
                  <Settings2 data-icon="inline-start" aria-hidden />
                  {t("admission_no_settings")}
                </Button>
              </Can>
              <Can perm="student_import:view">
                <Button variant="outline" asChild>
                  <Link href="/admin/students/import">
                    <Upload data-icon="inline-start" aria-hidden />
                    {t("import")}
                  </Link>
                </Button>
              </Can>
              <Can perm="student:add">
                <Button asChild>
                  <Link href="/admin/students/new">
                    <Plus data-icon="inline-start" aria-hidden />
                    {t("admit_student")}
                  </Link>
                </Button>
              </Can>
            </>
          ) : null
        }
      />
      {selectedIds.length > 0 ? (
        <div
          className="mb-3 flex flex-wrap items-center gap-2 rounded-md border bg-muted/40 p-2"
          role="region"
          aria-label={t("bulk_actions")}
        >
          <span className="text-sm">{t("selected_count", { count: selectedIds.length })}</span>
          {mode !== "bulk" && canDisable ? (
            <Button size="sm" variant="outline" onClick={() => setDialog("bulk-disable")}>
              <Ban data-icon="inline-start" aria-hidden />
              {t("disable_selected")}
            </Button>
          ) : null}
          {canDelete ? (
            <Button size="sm" variant="destructive" onClick={() => setDialog("bulk-delete")}>
              <Trash2 data-icon="inline-start" aria-hidden />
              {t("delete_selected")}
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={clearSelection}>
            {t("clear_selection")}
          </Button>
        </div>
      ) : null}
      <DataTable
        label={t(titleKey)}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="students"
        searchPlaceholder={t("search_placeholder")}
        toolbar={toolbar}
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("view"),
                icon: Eye,
                onSelect: () => router.push(`/admin/students/${row.id}`),
                hidden: !canView,
              },
              {
                label: t("enable"),
                icon: UserCheck,
                onSelect: () => setEnabling(row),
                hidden: !canDisable || row.is_active,
              },
            ]}
          />
        )}
      />
      <AdmissionSettingsDialog
        open={dialog === "settings"}
        onOpenChange={(o) => !o && setDialog(null)}
      />
      <DisableDialog
        open={dialog === "bulk-disable"}
        onOpenChange={(o) => !o && setDialog(null)}
        title={t("disable_selected_title", { count: selectedIds.length })}
        pending={bulkDisable.isPending}
        onSubmit={(values) =>
          bulkDisable.mutate(
            {
              student_ids: selectedIds,
              disable_reason_id: values.disable_reason_id,
              note: values.note || null,
            },
            {
              onSuccess: (r) => {
                toast.success(t("bulk_done", { count: r.affected }));
                setDialog(null);
                clearSelection();
              },
            },
          )
        }
      />
      {dialog === "bulk-delete" ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t("delete_selected_title", { count: selectedIds.length })}
          description={t("soft_delete_hint")}
          confirmLabel={t("delete_selected")}
          destructive
          pending={bulkDelete.isPending}
          onConfirm={() =>
            bulkDelete.mutate(selectedIds, {
              onSuccess: (r) => {
                toast.success(t("bulk_done", { count: r.affected }));
                setDialog(null);
                clearSelection();
              },
            })
          }
        />
      ) : null}
      {enabling ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setEnabling(null)}
          title={t("enable_title", { name: enabling.full_name })}
          confirmLabel={t("enable")}
          pending={enable.isPending}
          onConfirm={() =>
            enable.mutate(enabling.id, {
              onSuccess: () => {
                toast.success(t("enabled"));
                setEnabling(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
