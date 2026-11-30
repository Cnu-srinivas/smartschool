"use client";

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type RowData,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Loader2,
  Search,
  Settings2,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState, type ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Page } from "@/lib/api-types";

import { downloadCsv, toCsv, type CsvCell } from "./csv";
import { PAGE_SIZES, type DataTableState } from "./use-data-table-state";

declare module "@tanstack/react-table" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- signature must match the library's
  interface ColumnMeta<TData extends RowData, TValue> {
    /** Plain-text label for the visibility menu and CSV header (defaults to a string header or the id). */
    label?: string;
    /** CSV value; defaults to the accessor value. */
    csv?: (row: TData) => CsvCell;
    headerClassName?: string;
    cellClassName?: string;
  }
}

const ACTIONS_COLUMN_ID = "_actions";

function sortToState(sort: string | undefined): SortingState {
  if (!sort) return [];
  return sort.startsWith("-") ? [{ id: sort.slice(1), desc: true }] : [{ id: sort, desc: false }];
}

export interface DataTableProps<TData> {
  /** Column ids double as server sort fields; opt into sorting with `enableSorting: true`. */
  columns: ColumnDef<TData>[];
  data: Page<TData> | undefined;
  state: DataTableState;
  isLoading?: boolean;
  isFetching?: boolean;
  error?: unknown;
  onRetry?: () => void;
  getRowId?: (row: TData) => string;
  rowActions?: (row: TData) => ReactNode;
  /** Filters rendered next to the search box. */
  toolbar?: ReactNode;
  searchable?: boolean;
  searchPlaceholder?: string;
  /** Enables "Export CSV" (current page, visible columns). */
  exportFileName?: string;
  emptyState?: ReactNode;
  /** Accessible table name. */
  label: string;
}

export function DataTable<TData>({
  columns,
  data,
  state,
  isLoading = false,
  isFetching = false,
  error,
  onRetry,
  getRowId,
  rowActions,
  toolbar,
  searchable = true,
  searchPlaceholder,
  exportFileName,
  emptyState,
  label,
}: DataTableProps<TData>) {
  const t = useTranslations("dataTable");
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({});

  const allColumns = useMemo<ColumnDef<TData>[]>(() => {
    if (!rowActions) return columns;
    return [
      ...columns,
      {
        id: ACTIONS_COLUMN_ID,
        header: () => <span className="sr-only">{t("actions")}</span>,
        cell: ({ row }) => <div className="flex justify-end">{rowActions(row.original)}</div>,
        enableHiding: false,
        enableSorting: false,
        meta: { headerClassName: "w-12" },
      },
    ];
  }, [columns, rowActions, t]);

  const items = useMemo(() => data?.items ?? [], [data]);
  const total = data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / state.size));
  const sorting = useMemo(() => sortToState(state.sort), [state.sort]);

  const table = useReactTable({
    data: items,
    columns: allColumns,
    getRowId,
    state: { sorting, columnVisibility },
    defaultColumn: { enableSorting: false },
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
    pageCount,
    enableSortingRemoval: true,
    onSortingChange: (updater) => {
      const next = typeof updater === "function" ? updater(sorting) : updater;
      const first = next[0];
      state.setSort(first ? `${first.desc ? "-" : ""}${first.id}` : undefined);
    },
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
  });

  const columnLabel = (id: string, def: ColumnDef<TData>): string =>
    def.meta?.label ?? (typeof def.header === "string" ? def.header : id);

  const exportCsv = () => {
    const leaves = table.getVisibleLeafColumns().filter((c) => c.id !== ACTIONS_COLUMN_ID);
    const headers = leaves.map((c) => columnLabel(c.id, c.columnDef));
    const rows = table.getRowModel().rows.map((row) =>
      leaves.map((c) => {
        const custom = c.columnDef.meta?.csv;
        if (custom) return custom(row.original);
        const value: unknown = row.getValue(c.id);
        return typeof value === "string" || typeof value === "number" || typeof value === "boolean"
          ? value
          : value === null || value === undefined
            ? ""
            : JSON.stringify(value);
      }),
    );
    downloadCsv(exportFileName ?? "export", toCsv(headers, rows));
  };

  const visibleColumnCount = table.getVisibleLeafColumns().length;
  const from = total === 0 ? 0 : (state.page - 1) * state.size + 1;
  const to = Math.min(state.page * state.size, total);
  const hideableColumns = table.getAllLeafColumns().filter((c) => c.getCanHide());

  let body: ReactNode;
  if (isLoading) {
    body = Array.from({ length: Math.min(state.size, 8) }, (_, i) => (
      <TableRow key={`skeleton-${i}`}>
        {Array.from({ length: visibleColumnCount }, (_, j) => (
          <TableCell key={j}>
            <Skeleton className="h-5 w-full max-w-40" />
          </TableCell>
        ))}
      </TableRow>
    ));
  } else if (error) {
    body = (
      <TableRow>
        <TableCell colSpan={visibleColumnCount} className="whitespace-normal">
          <ErrorState error={error} onRetry={onRetry} />
        </TableCell>
      </TableRow>
    );
  } else if (items.length === 0) {
    body = (
      <TableRow>
        <TableCell colSpan={visibleColumnCount} className="p-4 whitespace-normal">
          {emptyState ?? (
            <EmptyState
              title={state.params.q ? t("no_results") : t("empty")}
              description={state.params.q ? t("no_results_hint") : undefined}
              className="border-0"
            />
          )}
        </TableCell>
      </TableRow>
    );
  } else {
    body = table.getRowModel().rows.map((row) => (
      <TableRow key={row.id}>
        {row.getVisibleCells().map((cell) => (
          <TableCell key={cell.id} className={cell.column.columnDef.meta?.cellClassName}>
            {flexRender(cell.column.columnDef.cell, cell.getContext())}
          </TableCell>
        ))}
      </TableRow>
    ));
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {searchable ? (
          <InputGroup className="w-full sm:max-w-xs">
            <InputGroupAddon>
              <Search aria-hidden />
            </InputGroupAddon>
            <InputGroupInput
              type="search"
              value={state.search}
              onChange={(event) => state.setSearch(event.target.value)}
              placeholder={searchPlaceholder ?? t("search")}
              aria-label={searchPlaceholder ?? t("search")}
            />
          </InputGroup>
        ) : null}
        {toolbar}
        <div className="ms-auto flex items-center gap-2">
          {isFetching && !isLoading ? (
            <Loader2
              className="size-4 animate-spin text-muted-foreground"
              aria-label={t("refreshing")}
            />
          ) : null}
          {exportFileName ? (
            <Button variant="outline" size="sm" onClick={exportCsv} disabled={items.length === 0}>
              <Download data-icon="inline-start" aria-hidden />
              {t("export_csv")}
            </Button>
          ) : null}
          {hideableColumns.length > 0 ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm">
                  <Settings2 data-icon="inline-start" aria-hidden />
                  {t("columns")}
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuLabel>{t("toggle_columns")}</DropdownMenuLabel>
                <DropdownMenuSeparator />
                {hideableColumns.map((column) => (
                  <DropdownMenuCheckboxItem
                    key={column.id}
                    checked={column.getIsVisible()}
                    onCheckedChange={(value) => column.toggleVisibility(value)}
                    onSelect={(event) => event.preventDefault()}
                  >
                    {columnLabel(column.id, column.columnDef)}
                  </DropdownMenuCheckboxItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border">
        <Table aria-label={label} aria-busy={isLoading || isFetching}>
          <TableHeader className="bg-muted/50">
            {table.getHeaderGroups().map((group) => (
              <TableRow key={group.id}>
                {group.headers.map((header) => {
                  const sorted = header.column.getIsSorted();
                  const canSort = header.column.getCanSort();
                  const content = header.isPlaceholder
                    ? null
                    : flexRender(header.column.columnDef.header, header.getContext());
                  return (
                    <TableHead
                      key={header.id}
                      className={header.column.columnDef.meta?.headerClassName}
                      aria-sort={
                        sorted === "asc"
                          ? "ascending"
                          : sorted === "desc"
                            ? "descending"
                            : undefined
                      }
                    >
                      {canSort ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          className="-ms-2.5"
                          onClick={header.column.getToggleSortingHandler()}
                        >
                          {content}
                          {sorted === "asc" ? (
                            <ArrowUp aria-hidden />
                          ) : sorted === "desc" ? (
                            <ArrowDown aria-hidden />
                          ) : (
                            <ArrowUpDown className="opacity-40" aria-hidden />
                          )}
                        </Button>
                      ) : (
                        content
                      )}
                    </TableHead>
                  );
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>{body}</TableBody>
        </Table>
      </div>

      <div className="flex flex-col-reverse items-center justify-between gap-3 sm:flex-row">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {t("showing", { from, to, total })}
        </p>
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted-foreground" id="page-size-label">
              {t("rows_per_page")}
            </span>
            <Select value={String(state.size)} onValueChange={(v) => state.setSize(Number(v))}>
              <SelectTrigger size="sm" className="w-20" aria-labelledby="page-size-label">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {PAGE_SIZES.map((size) => (
                  <SelectItem key={size} value={String(size)}>
                    {size}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <span className="text-sm tabular-nums">
            {t("page_of", { page: state.page, pages: pageCount })}
          </span>
          <div className="flex items-center gap-1">
            <Button
              variant="outline"
              size="icon-sm"
              onClick={() => state.setPage(state.page - 1)}
              disabled={state.page <= 1 || isLoading}
              aria-label={t("previous_page")}
            >
              <ChevronLeft className="rtl:rotate-180" aria-hidden />
            </Button>
            <Button
              variant="outline"
              size="icon-sm"
              onClick={() => state.setPage(state.page + 1)}
              disabled={state.page >= pageCount || isLoading}
              aria-label={t("next_page")}
            >
              <ChevronRight className="rtl:rotate-180" aria-hidden />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
