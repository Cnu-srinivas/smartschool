"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { CalendarCheck, Globe, Info, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch, type DefaultValues } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  DatePicker,
  EntityFormSheet,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useMe } from "@/lib/auth/auth-provider";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";

import { calendarApi, useAnnualEntries, useCalendarMutation, useHolidayTypes } from "../api";
import {
  annualEntryFormSchema,
  type AnnualEntry,
  type AnnualEntryFormValues,
  type AnnualEntryListParams,
} from "../schemas";
import { ClassSectionsField } from "./fields";
import { ColorDot } from "./holiday-types-page";

const ENTRY_FIELDS = [
  "holiday_type_id",
  "title",
  "description",
  "start_date",
  "end_date",
  "audience",
  "class_section_ids",
  "is_public",
] as const;

/** The holiday type is left empty on purpose (the user must pick one). */
function emptyEntry(): DefaultValues<AnnualEntryFormValues> {
  return {
    title: "",
    description: "",
    start_date: toIsoDate(new Date()),
    end_date: null,
    audience: "school",
    class_section_ids: [],
    is_public: false,
  };
}

function toForm(e: AnnualEntry): AnnualEntryFormValues {
  return {
    holiday_type_id: e.holiday_type.id,
    title: e.title,
    description: e.description ?? "",
    start_date: e.start_date,
    end_date: e.end_date === e.start_date ? null : e.end_date,
    audience: e.audience,
    class_section_ids: e.class_sections.map((cs) => cs.id),
    is_public: e.is_public,
  };
}

function entryBody(values: AnnualEntryFormValues) {
  return {
    ...values,
    description: values.description || null,
    end_date: values.end_date || values.start_date,
    class_section_ids: values.audience === "class_sections" ? values.class_section_ids : [],
  };
}

/** Annual calendar of the selected academic year: holidays, vacations and activities. */
export function AnnualCalendarPage() {
  const t = useTranslations("calendar");
  const tCommon = useTranslations("common");
  const can = useCan();
  const me = useMe();
  const table = useDataTableState({ defaultSort: "start_date" });
  const [filters, setFilters] = useState<AnnualEntryListParams>({});
  const query = useAnnualEntries({ ...table.params, ...filters });
  const types = useHolidayTypes({ page: 1, size: 200 });
  const [editing, setEditing] = useState<AnnualEntry | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<AnnualEntry | null>(null);
  const remove = useCalendarMutation((id: number) => calendarApi.deleteEntry(id));
  const update = (next: AnnualEntryListParams) => {
    setFilters(next);
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<AnnualEntry>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("annual.entry_title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <span className="inline-flex items-center gap-2 font-medium">
            <ColorDot color={row.original.holiday_type.color} />
            {row.original.title}
            {row.original.is_public ? (
              <Globe className="size-3.5 text-muted-foreground" aria-label={t("annual.public")} />
            ) : null}
          </span>
        ),
      },
      {
        id: "type",
        header: t("annual.type"),
        meta: { csv: (row) => row.holiday_type.name },
        cell: ({ row }) => row.original.holiday_type.name,
      },
      {
        accessorKey: "start_date",
        header: t("annual.dates"),
        enableSorting: true,
        meta: { csv: (row) => `${row.start_date} - ${row.end_date}` },
        cell: ({ row }) => (
          <span>
            <DateText value={row.original.start_date} />
            {row.original.end_date !== row.original.start_date ? (
              <>
                {" – "}
                <DateText value={row.original.end_date} />
              </>
            ) : null}
            <span className="block text-xs text-muted-foreground">
              {t("annual.days", { count: row.original.days })}
            </span>
          </span>
        ),
      },
      {
        id: "audience",
        header: t("annual.audience"),
        meta: {
          csv: (row) =>
            row.audience === "school"
              ? t("entry_audience.school")
              : row.class_sections.map((c) => c.label).join(", "),
        },
        cell: ({ row }) =>
          row.original.audience === "school" ? (
            t("entry_audience.school")
          ) : (
            <span className="line-clamp-2 max-w-xs">
              {row.original.class_sections.map((c) => c.label).join(", ")}
            </span>
          ),
      },
      {
        accessorKey: "holiday_days",
        header: t("annual.attendance_days"),
        cell: ({ row }) =>
          row.original.holiday_type.counts_as_holiday ? (
            <span className="inline-flex items-center gap-1 tabular-nums">
              <CalendarCheck className="size-4 text-muted-foreground" aria-hidden />
              {row.original.holiday_days}
            </span>
          ) : (
            <span className="text-muted-foreground">{t("holiday_types.working_day")}</span>
          ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="annual_calendar:view">
      <PageHeader
        title={t("annual.title")}
        description={
          me.academic_year
            ? t("annual.description_year", { year: me.academic_year.name })
            : t("annual.description")
        }
        actions={
          <Can perm="annual_calendar:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("annual.add")}
            </Button>
          </Can>
        }
      />
      <Alert>
        <Info aria-hidden />
        <AlertDescription>{t("annual.sync_hint")}</AlertDescription>
      </Alert>
      <DataTable
        label={t("annual.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="annual-calendar"
        toolbar={
          <>
            <Select
              value={filters.holiday_type_id ? String(filters.holiday_type_id) : "all"}
              onValueChange={(v) =>
                update({ ...filters, holiday_type_id: v === "all" ? undefined : Number(v) })
              }
            >
              <SelectTrigger className="w-44" aria-label={t("annual.type")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("annual.all_types")}</SelectItem>
                {(types.data?.items ?? []).map((type) => (
                  <SelectItem key={type.id} value={String(type.id)}>
                    {type.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <DatePicker
              className="w-40"
              value={filters.date_from ?? null}
              placeholder={t("date_from")}
              aria-label={t("date_from")}
              onChange={(date) => update({ ...filters, date_from: date ?? undefined })}
            />
            <DatePicker
              className="w-40"
              value={filters.date_to ?? null}
              placeholder={t("date_to")}
              aria-label={t("date_to")}
              onChange={(date) => update({ ...filters, date_to: date ?? undefined })}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("annual_calendar:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("annual_calendar:delete"),
              },
            ]}
          />
        )}
      />
      <AnnualEntrySheet entry={editing} onClose={() => setEditing(undefined)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.title })}
          description={
            deleting.holiday_days > 0
              ? t("annual.delete_with_holidays", { count: deleting.holiday_days })
              : t("delete_description")
          }
          confirmLabel={tCommon("delete")}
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

export function AnnualEntrySheet({
  entry,
  onClose,
  initialValues,
}: {
  entry: AnnualEntry | null | undefined;
  onClose: () => void;
  initialValues?: AnnualEntryFormValues;
}) {
  const t = useTranslations("calendar");
  const open = entry !== undefined;
  const types = useHolidayTypes({ page: 1, size: 200, is_active: true });
  const form = useForm<AnnualEntryFormValues>({
    resolver: zodResolver(annualEntryFormSchema),
    defaultValues: initialValues ?? emptyEntry(),
  });
  const audience = useWatch({ control: form.control, name: "audience" });
  const typeId = useWatch({ control: form.control, name: "holiday_type_id" });
  const save = useCalendarMutation((values: AnnualEntryFormValues) =>
    entry
      ? calendarApi.updateEntry(entry.id, entryBody(values))
      : calendarApi.createEntry(entryBody(values)),
  );
  useEffect(() => {
    if (open) form.reset(entry ? toForm(entry) : (initialValues ?? emptyEntry()));
  }, [open, entry, form, initialValues]);

  const typeOptions = (types.data?.items ?? []).map((type) => ({
    value: String(type.id),
    label: type.counts_as_holiday ? `${type.name} · ${t("holiday_types.day_off")}` : type.name,
  }));
  if (entry && !typeOptions.some((o) => o.value === String(entry.holiday_type.id)))
    typeOptions.push({ value: String(entry.holiday_type.id), label: entry.holiday_type.name });
  const chosen = types.data?.items.find((type) => type.id === typeId);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={entry ? t("annual.edit") : t("annual.add")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (saved) => {
            toast.success(
              saved.holiday_days > 0
                ? t("annual.saved_with_holidays", { count: saved.holiday_days })
                : t("saved"),
            );
            onClose();
          },
          onError: (error) => applyServerErrors(error, form.setError, ENTRY_FIELDS),
        })
      }
    >
      <SelectField
        control={form.control}
        name="holiday_type_id"
        label={t("annual.type")}
        options={typeOptions}
        numeric
        required
        description={
          chosen
            ? chosen.counts_as_holiday
              ? t("annual.type_counts")
              : t("annual.type_not_counts")
            : undefined
        }
      />
      <TextField control={form.control} name="title" label={t("annual.entry_title")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField
          control={form.control}
          name="start_date"
          label={t("annual.start_date")}
          required
        />
        <DateField
          control={form.control}
          name="end_date"
          label={t("annual.end_date")}
          description={t("annual.end_date_hint")}
        />
      </div>
      <SelectField
        control={form.control}
        name="audience"
        label={t("annual.audience")}
        options={(["school", "class_sections"] as const).map((a) => ({
          value: a,
          label: t(`entry_audience.${a}`),
        }))}
      />
      {audience === "class_sections" ? (
        <ClassSectionsField
          control={form.control}
          name="class_section_ids"
          label={t("class_sections")}
          required
        />
      ) : null}
      <TextareaField control={form.control} name="description" label={t("description")} />
      <SwitchField
        control={form.control}
        name="is_public"
        label={t("annual.public")}
        description={t("annual.public_hint")}
      />
    </EntityFormSheet>
  );
}
