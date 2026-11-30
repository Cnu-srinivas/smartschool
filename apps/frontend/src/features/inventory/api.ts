import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";

import type {
  Category,
  InventoryReportParams,
  Issue,
  IssueListParams,
  Item,
  ItemListParams,
  ItemStock,
  Lookups,
  MasterListParams,
  Movement,
  MovementListParams,
  StockEntry,
  StockEntryListParams,
  StockReportRow,
  Store,
  Supplier,
} from "./schemas";

export type MasterKind = "categories" | "stores" | "suppliers";

/* ------------------------------------ Keys ------------------------------------ */

export const inventoryKeys = {
  all: ["inventory"] as const,
  masters: (kind: MasterKind, params: MasterListParams) =>
    [...inventoryKeys.all, kind, params] as const,
  lookups: () => [...inventoryKeys.all, "lookups"] as const,
  items: (params: ItemListParams) => [...inventoryKeys.all, "items", params] as const,
  lowStock: (params: ItemListParams) => [...inventoryKeys.all, "low-stock", params] as const,
  itemStock: (id: number) => [...inventoryKeys.all, "item-stock", id] as const,
  entries: (params: StockEntryListParams) => [...inventoryKeys.all, "entries", params] as const,
  movements: (params: MovementListParams) => [...inventoryKeys.all, "movements", params] as const,
  issues: (params: IssueListParams) => [...inventoryKeys.all, "issues", params] as const,
  reports: (kind: string, params: InventoryReportParams) =>
    [...inventoryKeys.all, "reports", kind, params] as const,
};

/* ---------------------------------- Fetchers ---------------------------------- */

const csvQuery = (params: InventoryReportParams) => ({
  query: { ...params, page: undefined, size: undefined, format: "csv" },
});

export const inventoryApi = {
  categories: (params: MasterListParams) =>
    api.get<Page<Category>>("/inventory/categories", { query: { ...params } }),
  stores: (params: MasterListParams) =>
    api.get<Page<Store>>("/inventory/stores", { query: { ...params } }),
  suppliers: (params: MasterListParams) =>
    api.get<Page<Supplier>>("/inventory/suppliers", { query: { ...params } }),
  createMaster: (kind: MasterKind, body: Record<string, unknown>) =>
    api.post<unknown>(`/inventory/${kind}`, body),
  updateMaster: (kind: MasterKind, id: number, body: Record<string, unknown>) =>
    api.patch<unknown>(`/inventory/${kind}/${id}`, body),
  deleteMaster: (kind: MasterKind, id: number) => api.delete(`/inventory/${kind}/${id}`),
  lookups: () => api.get<Lookups>("/inventory/lookups"),

  items: (params: ItemListParams) =>
    api.get<Page<Item>>("/inventory/items", { query: { ...params } }),
  lowStock: (params: ItemListParams) =>
    api.get<Page<Item>>("/inventory/items/low-stock", { query: { ...params } }),
  itemStock: (id: number) => api.get<ItemStock>(`/inventory/items/${id}/stock`),
  createItem: (body: Record<string, unknown>) => api.post<Item>("/inventory/items", body),
  updateItem: (id: number, body: Record<string, unknown>) =>
    api.patch<Item>(`/inventory/items/${id}`, body),
  deleteItem: (id: number) => api.delete(`/inventory/items/${id}`),

  entries: (params: StockEntryListParams) =>
    api.get<Page<StockEntry>>("/inventory/stock-entries", { query: { ...params } }),
  createEntry: (body: Record<string, unknown>) =>
    api.post<StockEntry>("/inventory/stock-entries", body),
  updateEntry: (id: number, body: Record<string, unknown>) =>
    api.patch<StockEntry>(`/inventory/stock-entries/${id}`, body),
  reverseEntry: (id: number) => api.delete(`/inventory/stock-entries/${id}`),
  uploadAttachment: (id: number, file: File) =>
    api.upload<StockEntry>(`/inventory/stock-entries/${id}/attachment`, file),
  downloadAttachment: (entry: StockEntry) =>
    api.download(
      `/inventory/stock-entries/${entry.id}/attachment`,
      entry.attachment_name ?? `stock-entry-${entry.id}`,
    ),
  removeAttachment: (id: number) => api.delete(`/inventory/stock-entries/${id}/attachment`),
  adjust: (body: Record<string, unknown>) =>
    api.post<Movement>("/inventory/stock-adjustments", body),
  movements: (params: MovementListParams) =>
    api.get<Page<Movement>>("/inventory/movements", { query: { ...params } }),

  issues: (params: IssueListParams) =>
    api.get<Page<Issue>>("/inventory/issues", { query: { ...params } }),
  createIssue: (body: Record<string, unknown>) => api.post<Issue>("/inventory/issues", body),
  returnIssue: (id: number, body: Record<string, unknown>) =>
    api.post<Issue>(`/inventory/issues/${id}/return`, body),
  cancelIssue: (id: number) => api.delete(`/inventory/issues/${id}`),

  stockReport: (params: InventoryReportParams) =>
    api.get<Page<StockReportRow>>("/inventory/reports/stock", { query: { ...params } }),
  stockInReport: (params: InventoryReportParams) =>
    api.get<Page<StockEntry>>("/inventory/reports/stock-in", { query: { ...params } }),
  issueReport: (params: InventoryReportParams) =>
    api.get<Page<Issue>>("/inventory/reports/issues", { query: { ...params } }),
  reportCsv: (kind: "stock" | "stock-in" | "issues", params: InventoryReportParams) =>
    api.download(`/inventory/reports/${kind}`, `inventory-${kind}-report.csv`, csvQuery(params)),
};

/* ----------------------------------- Hooks ----------------------------------- */

export function useMasters<T>(
  kind: MasterKind,
  params: MasterListParams,
  fetcher: (params: MasterListParams) => Promise<Page<T>>,
) {
  return useQuery({
    queryKey: inventoryKeys.masters(kind, params),
    queryFn: () => fetcher(params),
    placeholderData: keepPreviousData,
  });
}

export function useLookups(enabled = true) {
  return useQuery({
    queryKey: inventoryKeys.lookups(),
    queryFn: inventoryApi.lookups,
    staleTime: 60_000,
    enabled,
  });
}

export function useItems(params: ItemListParams) {
  return useQuery({
    queryKey: inventoryKeys.items(params),
    queryFn: () => inventoryApi.items(params),
    placeholderData: keepPreviousData,
  });
}

export function useLowStock(params: ItemListParams, enabled = true) {
  return useQuery({
    queryKey: inventoryKeys.lowStock(params),
    queryFn: () => inventoryApi.lowStock(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useItemStock(id: number | null) {
  return useQuery({
    queryKey: inventoryKeys.itemStock(id ?? 0),
    queryFn: () => inventoryApi.itemStock(id ?? 0),
    enabled: id !== null,
  });
}

export function useStockEntries(params: StockEntryListParams) {
  return useQuery({
    queryKey: inventoryKeys.entries(params),
    queryFn: () => inventoryApi.entries(params),
    placeholderData: keepPreviousData,
  });
}

export function useMovements(params: MovementListParams, enabled = true) {
  return useQuery({
    queryKey: inventoryKeys.movements(params),
    queryFn: () => inventoryApi.movements(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useIssues(params: IssueListParams) {
  return useQuery({
    queryKey: inventoryKeys.issues(params),
    queryFn: () => inventoryApi.issues(params),
    placeholderData: keepPreviousData,
  });
}

export function useInventoryReport<T>(
  kind: string,
  params: InventoryReportParams,
  fetcher: (params: InventoryReportParams) => Promise<Page<T>>,
) {
  return useQuery({
    queryKey: inventoryKeys.reports(kind, params),
    queryFn: () => fetcher(params),
    placeholderData: keepPreviousData,
  });
}

/** Any inventory mutation: refreshes every inventory query (stock levels change everywhere). */
export function useInventoryMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.all }),
  });
}
