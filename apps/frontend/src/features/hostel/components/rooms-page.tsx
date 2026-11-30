"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import {
  ArrowRightLeft,
  BedDouble,
  DoorOpen,
  Eye,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  DateField,
  EntityFormDialog,
  EntityFormSheet,
  MoneyField,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ClassSectionFilter, FilterSelect } from "@/features/transport/components/shared";
import { blankToNull } from "@/features/transport/schemas";
import { isApiError } from "@/lib/api-client";
import { Can, useCan, usePermission } from "@/lib/permissions";

import {
  hostelApi,
  useHostelMutation,
  useHostelOptions,
  useHostelStudent,
  useHostelStudents,
  useRoomTypes,
  useRooms,
} from "../api";
import {
  allocateFormSchema,
  roomFormSchema,
  transferFormSchema,
  vacateFormSchema,
  type AllocateFormValues,
  type HostelRoom,
  type HostelStudentRow,
  type RoomFormValues,
  type TransferFormValues,
  type VacateFormValues,
} from "../schemas";
import {
  AllocationStatusBadge,
  HostelFilter,
  LineStatusBadge,
  useHostelSyncSummary,
} from "./shared";

export function RoomsPage() {
  const t = useTranslations("hostel");
  const canStudents = usePermission("hostel_room", "view");
  return (
    <RequirePermission perm="hostel_room:view">
      <PageHeader title={t("rooms.title")} description={t("rooms.description")} />
      <Tabs defaultValue="rooms" className="space-y-4">
        <TabsList>
          <TabsTrigger value="rooms">{t("rooms.tab")}</TabsTrigger>
          {canStudents ? <TabsTrigger value="students">{t("students.tab")}</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="rooms">
          <RoomsTable />
        </TabsContent>
        <TabsContent value="students">
          <StudentsTable />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

/* ----------------------------------- Rooms ---------------------------------- */

function RoomsTable() {
  const t = useTranslations("hostel");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "hostel" });
  const [hostelId, setHostelId] = useState<number | undefined>(undefined);
  const [freeOnly, setFreeOnly] = useState<string | undefined>(undefined);
  const query = useRooms({
    ...table.params,
    hostel_id: hostelId,
    available: freeOnly === "true" || undefined,
  });
  const can = useCan();
  const [editing, setEditing] = useState<HostelRoom | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<HostelRoom | null>(null);
  const remove = useHostelMutation((id: number) => hostelApi.deleteRoom(id));

  const columns = useMemo<ColumnDef<HostelRoom>[]>(
    () => [
      { id: "hostel", accessorKey: "hostel_name", header: t("hostel"), enableSorting: true },
      {
        id: "room_no",
        accessorKey: "room_no",
        header: t("rooms.room_no"),
        enableSorting: true,
        enableHiding: false,
      },
      { id: "floor", accessorKey: "floor", header: t("rooms.floor"), enableSorting: true },
      { accessorKey: "room_type_name", header: t("rooms.room_type") },
      {
        id: "beds",
        accessorKey: "beds",
        header: t("rooms.beds"),
        enableSorting: true,
        meta: { csv: (row) => `${row.occupied}/${row.beds}` },
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.occupied} / {row.original.beds}
          </span>
        ),
      },
      {
        id: "cost_per_bed",
        accessorKey: "cost_per_bed",
        header: t("rooms.cost_per_bed"),
        enableSorting: true,
        cell: ({ row }) => <Money value={row.original.cost_per_bed} />,
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <>
      <div className="mb-3 flex justify-end">
        <Can perm="hostel_room:add">
          <Button onClick={() => setEditing(null)}>
            <Plus data-icon="inline-start" aria-hidden />
            {t("rooms.create")}
          </Button>
        </Can>
      </div>
      <DataTable
        label={t("rooms.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="hostel-rooms"
        toolbar={
          <>
            <HostelFilter
              value={hostelId}
              onChange={(v) => {
                setHostelId(v);
                table.resetPage();
              }}
            />
            <FilterSelect
              label={t("rooms.availability")}
              allLabel={t("rooms.all_rooms")}
              value={freeOnly}
              onChange={(v) => {
                setFreeOnly(v);
                table.resetPage();
              }}
              options={[{ value: "true", label: t("rooms.with_free_beds") }]}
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
                hidden: !can("hostel_room:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("hostel_room:delete"),
              },
            ]}
          />
        )}
      />
      <RoomFormSheet
        open={editing !== undefined}
        room={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: `${deleting.hostel_name} ${deleting.room_no}` })}
          description={t("rooms.delete_description")}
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
    </>
  );
}

const EMPTY_ROOM: RoomFormValues = {
  hostel_id: 0,
  room_type_id: 0,
  room_no: "",
  floor: "",
  beds: 2,
  cost_per_bed: "0.00",
  description: "",
  is_active: true,
};

function RoomFormSheet({
  open,
  room,
  onOpenChange,
}: {
  open: boolean;
  room: HostelRoom | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("hostel");
  const hostels = useHostelOptions(open);
  const types = useRoomTypes({ size: 200, sort: "name" }, open);
  const form = useForm<RoomFormValues>({
    resolver: zodResolver(roomFormSchema),
    defaultValues: EMPTY_ROOM,
  });
  const save = useHostelMutation((values: RoomFormValues) => {
    const body = {
      ...values,
      room_no: values.room_no.trim(),
      floor: blankToNull(values.floor),
      description: blankToNull(values.description),
    };
    return room ? hostelApi.updateRoom(room.id, body) : hostelApi.createRoom(body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        room
          ? {
              hostel_id: room.hostel_id,
              room_type_id: room.room_type_id,
              room_no: room.room_no,
              floor: room.floor ?? "",
              beds: room.beds,
              cost_per_bed: room.cost_per_bed,
              description: room.description ?? "",
              is_active: room.is_active,
            }
          : EMPTY_ROOM,
      );
  }, [open, room, form]);
  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={room ? t("rooms.edit_title") : t("rooms.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(room ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "hostel_id",
              "room_type_id",
              "room_no",
              "beds",
              "cost_per_bed",
            ]),
        })
      }
    >
      <SelectField
        control={form.control}
        name="hostel_id"
        label={t("hostel")}
        numeric
        required
        options={(hostels.data?.items ?? []).map((h) => ({ value: String(h.id), label: h.name }))}
      />
      <SelectField
        control={form.control}
        name="room_type_id"
        label={t("rooms.room_type")}
        numeric
        required
        options={(types.data?.items ?? []).map((rt) => ({ value: String(rt.id), label: rt.name }))}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="room_no" label={t("rooms.room_no")} required />
        <TextField control={form.control} name="floor" label={t("rooms.floor")} />
        <NumberField
          control={form.control}
          name="beds"
          label={t("rooms.beds")}
          min={1}
          max={100}
          required
        />
        <MoneyField
          control={form.control}
          name="cost_per_bed"
          label={t("rooms.cost_per_bed")}
          description={t("rooms.cost_hint")}
          required
        />
      </div>
      <TextareaField control={form.control} name="description" label={t("description")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormSheet>
  );
}

/* --------------------------------- Students --------------------------------- */

function usePaidLinesToast() {
  const t = useTranslations("hostel");
  return (error: unknown) => {
    if (isApiError(error) && error.code === "paid_lines_affected") {
      const details = error.details as { periods?: string[] } | null;
      toast.error(t("paid_lines_affected", { periods: (details?.periods ?? []).join(", ") }));
      return true;
    }
    if (isApiError(error)) toast.error(error.message);
    return false;
  };
}

function StudentsTable() {
  const t = useTranslations("hostel");
  const table = useDataTableState({ defaultSort: "student_name" });
  const [classSectionId, setClassSectionId] = useState<number | undefined>(undefined);
  const [hostelId, setHostelId] = useState<number | undefined>(undefined);
  const [allocated, setAllocated] = useState<string | undefined>(undefined);
  const query = useHostelStudents({
    ...table.params,
    class_section_id: classSectionId,
    hostel_id: hostelId,
    allocated: allocated === undefined ? undefined : allocated === "true",
  });
  const can = useCan();
  const [allocating, setAllocating] = useState<HostelStudentRow | null>(null);
  const [transferring, setTransferring] = useState<HostelStudentRow | null>(null);
  const [vacating, setVacating] = useState<HostelStudentRow | null>(null);
  const [viewing, setViewing] = useState<HostelStudentRow | null>(null);
  const summary = useHostelSyncSummary();
  const generate = useHostelMutation(() => hostelApi.generate({ hostel_id: hostelId ?? null }));

  const columns = useMemo<ColumnDef<HostelStudentRow>[]>(
    () => [
      {
        id: "student_name",
        accessorKey: "student_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            <p className="font-medium">{row.original.student_name}</p>
            <p className="text-xs text-muted-foreground">{row.original.admission_no}</p>
          </div>
        ),
      },
      { accessorKey: "class_section_label", header: t("class_section") },
      {
        id: "room",
        header: t("students.room"),
        meta: {
          csv: (row) =>
            row.allocation ? `${row.allocation.hostel_name} ${row.allocation.room_no}` : "",
        },
        cell: ({ row }) =>
          row.original.allocation ? (
            <div>
              <p>
                {row.original.allocation.hostel_name} · {row.original.allocation.room_no}
              </p>
              <p className="text-xs text-muted-foreground">
                {row.original.allocation.room_type_name}
                {row.original.allocation.bed_label ? ` · ${row.original.allocation.bed_label}` : ""}
              </p>
            </div>
          ) : (
            <span className="text-muted-foreground">{t("students.no_room")}</span>
          ),
      },
      {
        id: "since",
        header: t("students.since"),
        meta: { csv: (row) => row.allocation?.start_date ?? "" },
        cell: ({ row }) => <DateText value={row.original.allocation?.start_date} />,
      },
      {
        accessorKey: "billed_total",
        header: t("billed"),
        cell: ({ row }) => <Money value={row.original.billed_total} />,
      },
      {
        accessorKey: "balance",
        header: t("balance"),
        cell: ({ row }) => <Money value={row.original.balance} />,
      },
    ],
    [t],
  );

  return (
    <>
      <div className="mb-3 flex justify-end">
        <Can perm="hostel_room:edit">
          <Button
            variant="outline"
            disabled={generate.isPending}
            onClick={() =>
              generate.mutate(undefined, {
                onSuccess: (result) => {
                  toast.success(summary(result));
                  if (result.unpriced_rooms.length)
                    toast.warning(t("unpriced_rooms", { rooms: result.unpriced_rooms.join(", ") }));
                },
              })
            }
          >
            {generate.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <RefreshCw data-icon="inline-start" aria-hidden />
            )}
            {t("generate")}
          </Button>
        </Can>
      </div>
      <DataTable
        label={t("students.tab")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.enrollment_id)}
        exportFileName="hostel-students"
        searchPlaceholder={t("students.search")}
        toolbar={
          <>
            <ClassSectionFilter
              value={classSectionId}
              onChange={(v) => {
                setClassSectionId(v);
                table.resetPage();
              }}
            />
            <HostelFilter
              value={hostelId}
              onChange={(v) => {
                setHostelId(v);
                table.resetPage();
              }}
            />
            <FilterSelect
              label={t("students.bed")}
              allLabel={t("students.all_students")}
              value={allocated}
              onChange={(v) => {
                setAllocated(v);
                table.resetPage();
              }}
              options={[
                { value: "true", label: t("students.with_room") },
                { value: "false", label: t("students.without_room") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("students.allocate"),
                icon: BedDouble,
                onSelect: () => setAllocating(row),
                hidden: Boolean(row.allocation) || !can("hostel_room:add"),
              },
              {
                label: t("students.transfer"),
                icon: ArrowRightLeft,
                onSelect: () => setTransferring(row),
                hidden: row.allocation?.status !== "active" || !can("hostel_room:edit"),
              },
              { label: t("students.details"), icon: Eye, onSelect: () => setViewing(row) },
              {
                label: t("students.vacate"),
                icon: DoorOpen,
                destructive: true,
                onSelect: () => setVacating(row),
                hidden: row.allocation?.status !== "active" || !can("hostel_room:edit"),
              },
            ]}
          />
        )}
      />
      <AllocateDialog row={allocating} onClose={() => setAllocating(null)} />
      <TransferDialog row={transferring} onClose={() => setTransferring(null)} />
      <VacateDialog row={vacating} onClose={() => setVacating(null)} />
      <DetailSheet row={viewing} onClose={() => setViewing(null)} />
    </>
  );
}

function useRoomOptions(open: boolean, keepRoomId?: number) {
  const t = useTranslations("hostel");
  const rooms = useRooms({ size: 200, sort: "hostel", is_active: true }, open);
  return (rooms.data?.items ?? []).map((r) => ({
    value: String(r.id),
    label: `${r.hostel_name} · ${r.room_no} (${t("free_beds", { free: r.available, beds: r.beds })})`,
    disabled: r.available <= 0 && r.id !== keepRoomId,
  }));
}

export function AllocateDialog({
  row,
  onClose,
}: {
  row: HostelStudentRow | null;
  onClose: () => void;
}) {
  const t = useTranslations("hostel");
  const open = row !== null;
  const options = useRoomOptions(open);
  const summary = useHostelSyncSummary();
  const failed = usePaidLinesToast();
  const form = useForm<AllocateFormValues>({
    resolver: zodResolver(allocateFormSchema),
    defaultValues: { student_id: 0, room_id: 0, bed_label: "", date: "", note: "" },
  });
  const save = useHostelMutation(
    (values: AllocateFormValues) =>
      hostelApi.allocate({
        student_id: values.student_id,
        room_id: values.room_id,
        bed_label: blankToNull(values.bed_label),
        start_date: values.date || null,
        note: blankToNull(values.note),
      }),
    { silentError: true },
  );
  useEffect(() => {
    if (row)
      form.reset({ student_id: row.student_id, room_id: 0, bed_label: "", date: "", note: "" });
  }, [row, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("students.allocate_title", { name: row?.student_name ?? "" })}
      description={t("students.allocate_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (result) => {
            toast.success(t("students.allocated"));
            toast.info(summary(result.sync));
            onClose();
          },
          onError: (error) => {
            if (!applyServerErrors(error, form.setError, ["room_id", "bed_label"])) failed(error);
          },
        })
      }
    >
      <SelectField
        control={form.control}
        name="room_id"
        label={t("students.room")}
        numeric
        required
        options={options}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="bed_label" label={t("students.bed_label")} />
        <DateField
          control={form.control}
          name="date"
          label={t("students.start_date")}
          description={t("students.start_hint")}
        />
      </div>
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

function TransferDialog({ row, onClose }: { row: HostelStudentRow | null; onClose: () => void }) {
  const t = useTranslations("hostel");
  const open = row !== null;
  const options = useRoomOptions(open, row?.allocation?.room_id);
  const summary = useHostelSyncSummary();
  const failed = usePaidLinesToast();
  const form = useForm<TransferFormValues>({
    resolver: zodResolver(transferFormSchema),
    defaultValues: { room_id: 0, bed_label: "", effective_date: "", note: "" },
  });
  const save = useHostelMutation(
    (values: TransferFormValues) =>
      hostelApi.transfer(row?.allocation?.id ?? 0, {
        room_id: values.room_id,
        bed_label: blankToNull(values.bed_label),
        effective_date: values.effective_date,
        note: blankToNull(values.note),
      }),
    { silentError: true },
  );
  useEffect(() => {
    if (row?.allocation)
      form.reset({
        room_id: row.allocation.room_id,
        bed_label: row.allocation.bed_label ?? "",
        effective_date: "",
        note: "",
      });
  }, [row, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("students.transfer_title", { name: row?.student_name ?? "" })}
      description={t("students.transfer_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (result) => {
            toast.success(t("students.transferred"));
            toast.info(summary(result.sync));
            onClose();
          },
          onError: (error) => {
            if (!applyServerErrors(error, form.setError, ["room_id", "effective_date"]))
              failed(error);
          },
        })
      }
    >
      <SelectField
        control={form.control}
        name="room_id"
        label={t("students.new_room")}
        numeric
        required
        options={options}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="bed_label" label={t("students.bed_label")} />
        <DateField
          control={form.control}
          name="effective_date"
          label={t("students.transfer_date")}
          required
        />
      </div>
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

function VacateDialog({ row, onClose }: { row: HostelStudentRow | null; onClose: () => void }) {
  const t = useTranslations("hostel");
  const summary = useHostelSyncSummary();
  const failed = usePaidLinesToast();
  const form = useForm<VacateFormValues>({
    resolver: zodResolver(vacateFormSchema),
    defaultValues: { vacate_date: "", note: "" },
  });
  const save = useHostelMutation(
    (values: VacateFormValues) =>
      hostelApi.vacate(row?.allocation?.id ?? 0, {
        vacate_date: values.vacate_date,
        note: blankToNull(values.note),
      }),
    { silentError: true },
  );
  useEffect(() => {
    if (row) form.reset({ vacate_date: "", note: "" });
  }, [row, form]);
  return (
    <EntityFormDialog
      open={row !== null}
      onOpenChange={(next) => !next && onClose()}
      title={t("students.vacate_title", { name: row?.student_name ?? "" })}
      description={t("students.vacate_hint")}
      form={form}
      pending={save.isPending}
      submitLabel={t("students.vacate")}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (result) => {
            toast.success(t("students.vacated"));
            toast.info(summary(result.sync));
            onClose();
          },
          onError: (error) => {
            if (!applyServerErrors(error, form.setError, ["vacate_date"])) failed(error);
          },
        })
      }
    >
      <DateField
        control={form.control}
        name="vacate_date"
        label={t("students.vacate_date")}
        required
      />
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

function DetailSheet({ row, onClose }: { row: HostelStudentRow | null; onClose: () => void }) {
  const t = useTranslations("hostel");
  const query = useHostelStudent(row?.student_id ?? null);
  return (
    <Sheet open={row !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-3xl">
        <SheetHeader>
          <SheetTitle>{row?.student_name}</SheetTitle>
          <SheetDescription>
            {row ? `${row.admission_no} · ${row.class_section_label}` : null}
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-6 px-4 pb-6">
          {query.isPending ? (
            <Skeleton className="h-64 w-full" />
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-3">
                <StatCard label={t("billed")} value={<Money value={query.data.billed_total} />} />
                <StatCard label={t("paid")} value={<Money value={query.data.paid_total} />} />
                <StatCard label={t("balance")} value={<Money value={query.data.balance} />} />
              </div>
              <section className="space-y-2">
                <h3 className="font-medium">{t("students.history")}</h3>
                {query.data.allocations.length === 0 ? (
                  <EmptyState icon={BedDouble} title={t("students.no_history")} />
                ) : (
                  <div className="overflow-x-auto rounded-md border">
                    <Table aria-label={t("students.history")}>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{t("hostel")}</TableHead>
                          <TableHead>{t("rooms.room_no")}</TableHead>
                          <TableHead>{t("students.from")}</TableHead>
                          <TableHead>{t("students.to")}</TableHead>
                          <TableHead>{t("status")}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {query.data.allocations.map((a) => (
                          <TableRow key={a.id}>
                            <TableCell>{a.hostel_name}</TableCell>
                            <TableCell>
                              {a.room_no}
                              {a.bed_label ? ` · ${a.bed_label}` : ""}
                            </TableCell>
                            <TableCell>
                              <DateText value={a.start_date} />
                            </TableCell>
                            <TableCell>
                              {a.end_date ? <DateText value={a.end_date} /> : "—"}
                            </TableCell>
                            <TableCell>
                              <AllocationStatusBadge status={a.status} />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </section>
              <section className="space-y-2">
                <h3 className="font-medium">{t("students.fee_lines")}</h3>
                {query.data.fee_lines.length === 0 ? (
                  <EmptyState
                    title={t("students.no_lines")}
                    description={t("students.no_lines_hint")}
                  />
                ) : (
                  <div className="overflow-x-auto rounded-md border">
                    <Table aria-label={t("students.fee_lines")}>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{t("schedule.label")}</TableHead>
                          <TableHead>{t("rooms.room_no")}</TableHead>
                          <TableHead>{t("due_date")}</TableHead>
                          <TableHead className="text-end">{t("amount")}</TableHead>
                          <TableHead className="text-end">{t("paid")}</TableHead>
                          <TableHead className="text-end">{t("balance")}</TableHead>
                          <TableHead>{t("status")}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {query.data.fee_lines.map((line) => (
                          <TableRow key={line.fee_invoice_line_id}>
                            <TableCell>{line.label}</TableCell>
                            <TableCell>{line.room_no}</TableCell>
                            <TableCell>
                              <DateText value={line.due_date} />
                            </TableCell>
                            <TableCell className="text-end">
                              <Money value={line.amount} />
                            </TableCell>
                            <TableCell className="text-end">
                              <Money value={line.paid_amount} />
                            </TableCell>
                            <TableCell className="text-end">
                              <Money value={line.balance} />
                            </TableCell>
                            <TableCell>
                              <LineStatusBadge status={line.status} />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
                <p className="text-xs text-muted-foreground">{t("students.collect_hint")}</p>
              </section>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
