"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRightLeft, Bus, Eye, Loader2, Plus, RefreshCw, XCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  DateField,
  EntityFormDialog,
  SelectField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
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
import { isApiError } from "@/lib/api-client";
import { Can, useCan } from "@/lib/permissions";

import {
  transportApi,
  useRouteOptions,
  useRouteVehicles,
  useStops,
  useTransportMutation,
  useTransportStudent,
  useTransportStudents,
} from "../api";
import {
  assignFormSchema,
  blankToNull,
  cancelFormSchema,
  type AssignFormValues,
  type CancelFormValues,
  type TransportAssignment,
  type TransportAssignmentResult,
  type TransportStudentRow,
} from "../schemas";
import {
  AssignmentStatusBadge,
  ClassSectionFilter,
  FeeLineStatusBadge,
  FilterSelect,
  RouteFilter,
  useSyncSummary,
} from "./shared";

type Mode =
  { kind: "assign"; row: TransportStudentRow } | { kind: "change"; row: TransportStudentRow };

/** Toast for a 409 "paid_lines_affected" with the months involved. */
function usePaidLinesToast() {
  const t = useTranslations("transport");
  return (error: unknown) => {
    if (isApiError(error) && error.code === "paid_lines_affected") {
      const details = error.details as { months?: string[] } | null;
      toast.error(t("paid_lines_affected", { months: (details?.months ?? []).join(", ") }));
      return true;
    }
    return false;
  };
}

export function StudentTransportPage() {
  const t = useTranslations("transport");
  const table = useDataTableState({ defaultSort: "student_name" });
  const [classSectionId, setClassSectionId] = useState<number | undefined>(undefined);
  const [routeId, setRouteId] = useState<number | undefined>(undefined);
  const [assigned, setAssigned] = useState<string | undefined>(undefined);
  const query = useTransportStudents({
    ...table.params,
    class_section_id: classSectionId,
    route_id: routeId,
    assigned: assigned === undefined ? undefined : assigned === "true",
  });
  const can = useCan();
  const [mode, setMode] = useState<Mode | null>(null);
  const [stopping, setStopping] = useState<TransportStudentRow | null>(null);
  const [viewing, setViewing] = useState<TransportStudentRow | null>(null);
  const summary = useSyncSummary();
  const generate = useTransportMutation(() =>
    transportApi.generate({ class_section_id: classSectionId ?? null }),
  );

  const columns = useMemo<ColumnDef<TransportStudentRow>[]>(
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
        id: "route",
        header: t("route"),
        meta: { csv: (row) => row.assignment?.route_title ?? "" },
        cell: ({ row }) =>
          row.original.assignment ? (
            <div>
              <p>{row.original.assignment.route_title}</p>
              <p className="text-xs text-muted-foreground">
                {row.original.assignment.pickup_point_name}
                {row.original.assignment.vehicle_no
                  ? ` · ${row.original.assignment.vehicle_no}`
                  : ""}
              </p>
            </div>
          ) : (
            <span className="text-muted-foreground">{t("students.no_transport")}</span>
          ),
      },
      {
        id: "since",
        header: t("students.since"),
        meta: { csv: (row) => row.assignment?.start_date ?? "" },
        cell: ({ row }) => <DateText value={row.original.assignment?.start_date} />,
      },
      {
        id: "monthly_fee",
        header: t("monthly_fee"),
        meta: { csv: (row) => row.assignment?.monthly_fee ?? "" },
        cell: ({ row }) =>
          row.original.assignment?.monthly_fee ? (
            <Money value={row.original.assignment.monthly_fee} />
          ) : null,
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
    <RequirePermission perm="student_transport_fees:view">
      <PageHeader
        title={t("students.title")}
        description={t("students.description")}
        actions={
          <Can perm="student_transport_fees:edit">
            <Button
              variant="outline"
              disabled={generate.isPending}
              onClick={() =>
                generate.mutate(undefined, {
                  onSuccess: (result) => {
                    toast.success(summary(result));
                    if (result.missing_fee_points.length)
                      toast.warning(
                        t("missing_fees", { points: result.missing_fee_points.join(", ") }),
                      );
                  },
                })
              }
            >
              {generate.isPending ? (
                <Loader2 className="size-4 animate-spin" aria-hidden />
              ) : (
                <RefreshCw data-icon="inline-start" aria-hidden />
              )}
              {classSectionId ? t("generate_class") : t("generate")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("students.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.enrollment_id)}
        exportFileName="student-transport"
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
            <RouteFilter
              value={routeId}
              onChange={(v) => {
                setRouteId(v);
                table.resetPage();
              }}
            />
            <FilterSelect
              label={t("students.transport")}
              allLabel={t("students.all_students")}
              value={assigned}
              onChange={(v) => {
                setAssigned(v);
                table.resetPage();
              }}
              options={[
                { value: "true", label: t("students.with_transport") },
                { value: "false", label: t("students.without_transport") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("students.assign"),
                icon: Plus,
                onSelect: () => setMode({ kind: "assign", row }),
                hidden: Boolean(row.assignment) || !can("student_transport_fees:add"),
              },
              {
                label: t("students.change"),
                icon: ArrowRightLeft,
                onSelect: () => setMode({ kind: "change", row }),
                hidden:
                  !row.assignment ||
                  row.assignment.status !== "active" ||
                  !can("student_transport_fees:edit"),
              },
              {
                label: t("students.details"),
                icon: Eye,
                onSelect: () => setViewing(row),
              },
              {
                label: t("students.stop"),
                icon: XCircle,
                destructive: true,
                onSelect: () => setStopping(row),
                hidden:
                  !row.assignment ||
                  row.assignment.status !== "active" ||
                  !can("student_transport_fees:edit"),
              },
            ]}
          />
        )}
      />
      <AssignDialog mode={mode} onClose={() => setMode(null)} />
      <StopDialog row={stopping} onClose={() => setStopping(null)} />
      <DetailSheet row={viewing} onClose={() => setViewing(null)} />
    </RequirePermission>
  );
}

const EMPTY_ASSIGN: AssignFormValues = {
  route_id: 0,
  pickup_point_id: 0,
  vehicle_id: 0,
  date: "",
  note: "",
};

export function AssignDialog({ mode, onClose }: { mode: Mode | null; onClose: () => void }) {
  const t = useTranslations("transport");
  const open = mode !== null;
  const current = mode?.kind === "change" ? mode.row.assignment : null;
  const form = useForm<AssignFormValues>({
    resolver: zodResolver(assignFormSchema),
    defaultValues: EMPTY_ASSIGN,
  });
  const routeId = useWatch({ control: form.control, name: "route_id" });
  const routes = useRouteOptions(open);
  const stops = useStops(
    { route_id: routeId || undefined, size: 200, sort: "stop_order" },
    open && routeId > 0,
  );
  const vehicles = useRouteVehicles(
    { route_id: routeId || undefined, size: 200 },
    open && routeId > 0,
  );
  const summary = useSyncSummary();
  const paidLines = usePaidLinesToast();
  const save = useTransportMutation(
    (values: AssignFormValues): Promise<TransportAssignmentResult> => {
      const vehicle_id = values.vehicle_id > 0 ? values.vehicle_id : null;
      if (current)
        return transportApi.change(current.id, {
          route_id: values.route_id,
          pickup_point_id: values.pickup_point_id,
          vehicle_id,
          effective_date: values.date,
          note: blankToNull(values.note),
        });
      return transportApi.assign({
        student_id: mode?.row.student_id ?? 0,
        route_id: values.route_id,
        pickup_point_id: values.pickup_point_id,
        vehicle_id,
        start_date: values.date || null,
        note: blankToNull(values.note),
      });
    },
    { silentError: true },
  );

  useEffect(() => {
    if (!open) return;
    form.reset(
      current
        ? {
            route_id: current.route_id,
            pickup_point_id: current.pickup_point_id,
            vehicle_id: current.vehicle_id ?? 0,
            date: "",
            note: "",
          }
        : EMPTY_ASSIGN,
    );
  }, [open, current, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={
        current
          ? t("students.change_title", { name: mode?.row.student_name ?? "" })
          : t("students.assign_title", { name: mode?.row.student_name ?? "" })
      }
      description={current ? t("students.change_hint") : t("students.assign_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (result) => {
            toast.success(current ? t("students.changed") : t("students.assigned"));
            toast.info(summary(result.sync));
            if (result.sync.missing_fee_points.length)
              toast.warning(
                t("missing_fees", { points: result.sync.missing_fee_points.join(", ") }),
              );
            onClose();
          },
          onError: (error) => {
            if (paidLines(error)) return;
            if (
              !applyServerErrors(error, form.setError, [
                "route_id",
                "pickup_point_id",
                "vehicle_id",
              ])
            )
              toast.error(isApiError(error) ? error.message : String(error));
          },
        })
      }
    >
      <SelectField
        control={form.control}
        name="route_id"
        label={t("route")}
        numeric
        required
        options={(routes.data?.items ?? [])
          .filter((r) => r.is_active)
          .map((r) => ({ value: String(r.id), label: r.title }))}
      />
      <SelectField
        control={form.control}
        name="pickup_point_id"
        label={t("pickup_point")}
        numeric
        required
        disabled={!routeId}
        options={(stops.data?.items ?? []).map((s) => ({
          value: String(s.pickup_point_id),
          label: s.pickup_time
            ? `${s.stop_order}. ${s.pickup_point_name} (${s.pickup_time.slice(0, 5)})`
            : `${s.stop_order}. ${s.pickup_point_name}`,
        }))}
      />
      <SelectField
        control={form.control}
        name="vehicle_id"
        label={t("vehicle")}
        numeric
        disabled={!routeId}
        options={[
          { value: "0", label: t("students.no_vehicle") },
          ...(vehicles.data?.items ?? []).map((v) => ({
            value: String(v.vehicle_id),
            label: `${v.vehicle_no} (${v.assigned_students}/${v.capacity})`,
            disabled: v.assigned_students >= v.capacity && v.vehicle_id !== current?.vehicle_id,
          })),
        ]}
      />
      <DateField
        control={form.control}
        name="date"
        label={current ? t("students.effective_date") : t("students.start_date")}
        description={current ? t("students.effective_hint") : t("students.start_hint")}
        required={Boolean(current)}
      />
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

function StopDialog({ row, onClose }: { row: TransportStudentRow | null; onClose: () => void }) {
  const t = useTranslations("transport");
  const form = useForm<CancelFormValues>({
    resolver: zodResolver(cancelFormSchema),
    defaultValues: { effective_date: "", note: "" },
  });
  const summary = useSyncSummary();
  const paidLines = usePaidLinesToast();
  const save = useTransportMutation(
    (values: CancelFormValues) =>
      transportApi.cancel(row?.assignment?.id ?? 0, {
        effective_date: values.effective_date,
        note: blankToNull(values.note),
      }),
    { silentError: true },
  );
  useEffect(() => {
    if (row) form.reset({ effective_date: "", note: "" });
  }, [row, form]);
  return (
    <EntityFormDialog
      open={row !== null}
      onOpenChange={(next) => !next && onClose()}
      title={t("students.stop_title", { name: row?.student_name ?? "" })}
      description={t("students.stop_hint")}
      form={form}
      pending={save.isPending}
      submitLabel={t("students.stop")}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (result) => {
            toast.success(t("students.stopped"));
            toast.info(summary(result.sync));
            onClose();
          },
          onError: (error) => {
            if (paidLines(error)) return;
            if (!applyServerErrors(error, form.setError, ["effective_date", "note"]))
              toast.error(isApiError(error) ? error.message : String(error));
          },
        })
      }
    >
      <DateField
        control={form.control}
        name="effective_date"
        label={t("students.stop_from")}
        required
      />
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

function DetailSheet({ row, onClose }: { row: TransportStudentRow | null; onClose: () => void }) {
  const t = useTranslations("transport");
  const query = useTransportStudent(row?.student_id ?? null);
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
                {query.data.assignments.length === 0 ? (
                  <EmptyState icon={Bus} title={t("students.no_history")} />
                ) : (
                  <HistoryTable rows={query.data.assignments} />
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
                          <TableHead>{t("month")}</TableHead>
                          <TableHead>{t("pickup_point")}</TableHead>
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
                            <TableCell>
                              <DateText value={line.month} />
                            </TableCell>
                            <TableCell>{line.pickup_point_name}</TableCell>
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
                              <FeeLineStatusBadge status={line.status} />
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

function HistoryTable({ rows }: { rows: TransportAssignment[] }) {
  const t = useTranslations("transport");
  return (
    <div className="overflow-x-auto rounded-md border">
      <Table aria-label={t("students.history")}>
        <TableHeader>
          <TableRow>
            <TableHead>{t("route")}</TableHead>
            <TableHead>{t("pickup_point")}</TableHead>
            <TableHead>{t("vehicle")}</TableHead>
            <TableHead>{t("students.from")}</TableHead>
            <TableHead>{t("students.to")}</TableHead>
            <TableHead>{t("status")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((a) => (
            <TableRow key={a.id}>
              <TableCell>{a.route_title}</TableCell>
              <TableCell>{a.pickup_point_name}</TableCell>
              <TableCell>{a.vehicle_no ?? "—"}</TableCell>
              <TableCell>
                <DateText value={a.start_date} />
              </TableCell>
              <TableCell>{a.end_date ? <DateText value={a.end_date} /> : "—"}</TableCell>
              <TableCell>
                <AssignmentStatusBadge status={a.status} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
