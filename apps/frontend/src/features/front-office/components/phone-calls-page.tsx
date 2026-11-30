"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { PhoneIncoming, PhoneOutgoing, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormDialog,
  NumberField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";

import { frontOfficeApi, useFrontOfficeMutation, usePhoneCalls } from "../api";
import {
  blankToNull,
  phoneCallFormSchema,
  type CallType,
  type PhoneCall,
  type PhoneCallFormValues,
} from "../schemas";
import { DateRangeFilter, type DateRange } from "./shared";

interface Filters extends DateRange {
  call_type?: CallType;
  follow_up_due?: boolean;
}

const CALL_FIELDS = [
  "call_type",
  "name",
  "phone",
  "call_date",
  "follow_up_date",
  "duration_minutes",
  "description",
  "note",
] as const;

function emptyCall(): PhoneCallFormValues {
  return {
    call_type: "incoming",
    name: "",
    phone: "",
    call_date: toIsoDate(new Date()),
    follow_up_date: null,
    duration_minutes: null,
    description: "",
    note: "",
  };
}

function toForm(c: PhoneCall): PhoneCallFormValues {
  return {
    call_type: c.call_type,
    name: c.name ?? "",
    phone: c.phone,
    call_date: c.call_date,
    follow_up_date: c.follow_up_date,
    duration_minutes: c.duration_minutes,
    description: c.description ?? "",
    note: c.note ?? "",
  };
}

/** Phone call log (incoming / outgoing, with an optional follow-up date). */
export function PhoneCallsPage() {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-call_date" });
  const [filters, setFilters] = useState<Filters>({});
  const query = usePhoneCalls({ ...table.params, ...filters });
  const [editing, setEditing] = useState<PhoneCall | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<PhoneCall | null>(null);
  const remove = useFrontOfficeMutation((id: number) => frontOfficeApi.deleteCall(id));
  const update = (next: Filters) => {
    setFilters(next);
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<PhoneCall>[]>(
    () => [
      {
        accessorKey: "name",
        header: t("calls.caller"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            <span className="block font-medium">{row.original.name ?? "—"}</span>
            <span className="block text-xs text-muted-foreground" dir="ltr">
              {row.original.phone}
            </span>
          </div>
        ),
      },
      {
        accessorKey: "call_type",
        header: t("calls.type"),
        meta: { csv: (row) => t(`call_type.${row.call_type}`) },
        cell: ({ row }) => {
          const Icon = row.original.call_type === "incoming" ? PhoneIncoming : PhoneOutgoing;
          return (
            <span className="inline-flex items-center gap-1">
              <Icon className="size-4 text-muted-foreground" aria-hidden />
              {t(`call_type.${row.original.call_type}`)}
            </span>
          );
        },
      },
      {
        accessorKey: "call_date",
        header: t("calls.date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.call_date} />,
      },
      {
        accessorKey: "follow_up_date",
        header: t("calls.follow_up_date"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.follow_up_date ? <DateText value={row.original.follow_up_date} /> : "—",
      },
      {
        accessorKey: "duration_minutes",
        header: t("calls.duration"),
        cell: ({ row }) =>
          row.original.duration_minutes === null
            ? "—"
            : t("calls.minutes", { count: row.original.duration_minutes }),
      },
      {
        accessorKey: "description",
        header: t("description"),
        cell: ({ row }) => (
          <span className="line-clamp-2 max-w-xs">{row.original.description ?? "—"}</span>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="phone_call_log:view">
      <PageHeader
        title={t("calls.title")}
        description={t("calls.description")}
        actions={
          <Can perm="phone_call_log:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("calls.add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("calls.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="phone-call-log"
        toolbar={
          <>
            <Select
              value={filters.call_type ?? "all"}
              onValueChange={(v) =>
                update({ ...filters, call_type: v === "all" ? undefined : (v as CallType) })
              }
            >
              <SelectTrigger className="w-40" aria-label={t("calls.type")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("calls.all_types")}</SelectItem>
                <SelectItem value="incoming">{t("call_type.incoming")}</SelectItem>
                <SelectItem value="outgoing">{t("call_type.outgoing")}</SelectItem>
              </SelectContent>
            </Select>
            <DateRangeFilter
              value={filters}
              onChange={(range) => update({ ...filters, ...range })}
            />
            <div className="flex items-center gap-2">
              <Checkbox
                id="call-follow-up-due"
                checked={Boolean(filters.follow_up_due)}
                onCheckedChange={(checked) =>
                  update({ ...filters, follow_up_due: checked === true ? true : undefined })
                }
              />
              <Label htmlFor="call-follow-up-due">{t("calls.due_only")}</Label>
            </div>
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("phone_call_log:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("phone_call_log:delete"),
              },
            ]}
          />
        )}
      />
      <CallDialog call={editing} onClose={() => setEditing(undefined)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name ?? deleting.phone })}
          description={t("delete_description")}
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

function CallDialog({
  call,
  onClose,
}: {
  call: PhoneCall | null | undefined;
  onClose: () => void;
}) {
  const t = useTranslations("frontOffice");
  const open = call !== undefined;
  const form = useForm<PhoneCallFormValues>({
    resolver: zodResolver(phoneCallFormSchema),
    defaultValues: emptyCall(),
  });
  const save = useFrontOfficeMutation((values: PhoneCallFormValues) =>
    call
      ? frontOfficeApi.updateCall(call.id, blankToNull(values))
      : frontOfficeApi.createCall(blankToNull(values)),
  );
  useEffect(() => {
    if (open) form.reset(call ? toForm(call) : emptyCall());
  }, [open, call, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={call ? t("calls.edit") : t("calls.add")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(call ? t("saved") : t("created"));
            onClose();
          },
          onError: (error) => applyServerErrors(error, form.setError, CALL_FIELDS),
        })
      }
    >
      <SelectField
        control={form.control}
        name="call_type"
        label={t("calls.type")}
        required
        options={(["incoming", "outgoing"] as const).map((c) => ({
          value: c,
          label: t(`call_type.${c}`),
        }))}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="name" label={t("calls.caller")} />
        <TextField
          control={form.control}
          name="phone"
          label={t("phone")}
          type="tel"
          dir="ltr"
          required
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="call_date" label={t("calls.date")} required />
        <DateField control={form.control} name="follow_up_date" label={t("calls.follow_up_date")} />
      </div>
      <NumberField
        control={form.control}
        name="duration_minutes"
        label={t("calls.duration_minutes")}
        min={0}
        max={1440}
      />
      <TextareaField control={form.control} name="description" label={t("description")} />
      <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
    </EntityFormDialog>
  );
}
