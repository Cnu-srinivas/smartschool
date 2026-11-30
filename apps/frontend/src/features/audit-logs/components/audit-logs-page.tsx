"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { AsyncCombobox, DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { UserAccount } from "@/features/users/schemas";
import { usePermission } from "@/lib/permissions";

import { useAuditLogs } from "../api";
import {
  AUDIT_ACTIONS,
  AUDIT_ENTITY_TYPES,
  type AuditLog,
  type AuditLogListParams,
} from "../schemas";
import { AuditLogDetail } from "./audit-log-detail";

type Filters = Pick<AuditLogListParams, "action" | "entity_type" | "actor_user_id"> & {
  /** ISO dates from the pickers; converted to datetimes for the API. */
  from?: string;
  to?: string;
};

/**
 * The picked local calendar days as UTC instants: `date_from` = start of the first day
 * (inclusive), `date_to` = start of the day after the last one (exclusive, as the API expects).
 */
export function localDayRange(from?: string | null, to?: string | null) {
  const startOf = (day: string, plusDays = 0) => {
    const date = new Date(`${day}T00:00:00`);
    date.setDate(date.getDate() + plusDays);
    return date.toISOString();
  };
  return {
    date_from: from ? startOf(from) : undefined,
    date_to: to ? startOf(to, 1) : undefined,
  };
}

export function AuditLogsPage() {
  const t = useTranslations("auditLogs");
  const table = useDataTableState({ defaultSort: "-created_at", defaultSize: 50 });
  const [filters, setFilters] = useState<Filters>({});
  const canListUsers = usePermission("user_account", "view");
  const { from, to, ...rest } = filters;
  const query = useAuditLogs({
    ...table.params,
    ...rest,
    ...localDayRange(from, to),
  });
  const [selected, setSelected] = useState<AuditLog | null>(null);

  const updateFilter = (patch: Filters) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    table.resetPage();
  };
  const actionLabel = (action: string) =>
    t.has(`action_${action}`) ? t(`action_${action}`) : action;
  const hasFilters = Object.values(filters).some((v) => v !== undefined);

  const columns = useMemo<ColumnDef<AuditLog>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("when"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <DateText value={row.original.created_at} withTime className="whitespace-nowrap" />
        ),
      },
      {
        accessorKey: "actor_label",
        header: t("actor"),
        cell: ({ row }) =>
          row.original.actor_label ?? (
            <span className="text-muted-foreground">{t("system_actor")}</span>
          ),
      },
      {
        accessorKey: "action",
        header: t("action"),
        enableSorting: true,
        cell: ({ row }) => <Badge variant="outline">{actionLabel(row.original.action)}</Badge>,
      },
      {
        accessorKey: "entity_type",
        header: t("entity"),
        cell: ({ row }) => <span className="font-mono text-xs">{row.original.entity_type}</span>,
      },
      { accessorKey: "entity_id", header: t("entity_id") },
      {
        accessorKey: "ip_address",
        header: t("ip_address"),
        cell: ({ row }) => <span dir="ltr">{row.original.ip_address ?? "—"}</span>,
      },
    ],
    // actionLabel only depends on t
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [t],
  );

  const toolbar = (
    <>
      <Select
        value={filters.action ?? "all"}
        onValueChange={(value) => updateFilter({ action: value === "all" ? undefined : value })}
      >
        <SelectTrigger className="w-full sm:w-44" aria-label={t("filter_action")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_actions")}</SelectItem>
          {AUDIT_ACTIONS.map((action) => (
            <SelectItem key={action} value={action}>
              {actionLabel(action)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={filters.entity_type ?? "all"}
        onValueChange={(value) =>
          updateFilter({ entity_type: value === "all" ? undefined : value })
        }
      >
        <SelectTrigger className="w-full sm:w-44" aria-label={t("filter_entity")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_entities")}</SelectItem>
          {AUDIT_ENTITY_TYPES.map((entity) => (
            <SelectItem key={entity} value={entity}>
              {entity}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {canListUsers ? (
        <div className="w-full sm:w-52">
          <AsyncCombobox<UserAccount>
            endpoint="/users"
            toOption={(user) => ({
              value: user.id,
              label: user.full_name,
              description: user.username,
            })}
            value={filters.actor_user_id ?? null}
            onChange={(value) =>
              updateFilter({ actor_user_id: typeof value === "number" ? value : undefined })
            }
            placeholder={t("all_actors")}
            aria-label={t("filter_actor")}
          />
        </div>
      ) : null}
      <DatePicker
        className="w-full sm:w-44"
        value={filters.from}
        onChange={(value) => updateFilter({ from: value ?? undefined })}
        placeholder={t("date_from")}
      />
      <DatePicker
        className="w-full sm:w-44"
        value={filters.to}
        onChange={(value) => updateFilter({ to: value ?? undefined })}
        placeholder={t("date_to")}
      />
      {hasFilters ? (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            setFilters({});
            table.resetPage();
          }}
        >
          {t("clear_filters")}
        </Button>
      ) : null}
    </>
  );

  return (
    <RequirePermission perm="audit_log:view">
      <PageHeader title={t("title")} description={t("description")} />
      <DataTable
        label={t("title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        toolbar={toolbar}
        searchPlaceholder={t("search")}
        exportFileName="audit-logs"
        rowActions={(log) => (
          <RowActions
            actions={[{ label: t("view_details"), icon: Eye, onSelect: () => setSelected(log) }]}
          />
        )}
      />
      <AuditLogDetail log={selected} onClose={() => setSelected(null)} />
    </RequirePermission>
  );
}
