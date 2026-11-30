import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page, QueryParams } from "@/lib/api-types";

import type { Attachment, EntryInput, EntryPage, Head, LedgerKind } from "./schemas";

export const financeKeys = {
  all: ["finance"] as const,
  heads: (kind: LedgerKind, p: object) => [...financeKeys.all, kind, "heads", p] as const,
  entries: (kind: LedgerKind, p: object) => [...financeKeys.all, kind, "entries", p] as const,
  report: (name: string, p: object) => [...financeKeys.all, "report", name, p] as const,
};

const plural = (kind: LedgerKind) => (kind === "income" ? "incomes" : "expenses");

export interface EntryListParams extends ListParams {
  head_id?: number;
  date_from?: string;
  date_to?: string;
}

export const financeApi = {
  heads: (kind: LedgerKind, p: ListParams & { is_active?: boolean }) =>
    api.get<Page<Head>>(`/${kind}-heads`, { query: { ...p } }),
  createHead: (kind: LedgerKind, b: object) => api.post<Head>(`/${kind}-heads`, b),
  updateHead: (kind: LedgerKind, id: number, b: object) =>
    api.patch<Head>(`/${kind}-heads/${id}`, b),
  deleteHead: (kind: LedgerKind, id: number) => api.delete(`/${kind}-heads/${id}`),
  entries: (kind: LedgerKind, p: EntryListParams) =>
    api.get<EntryPage>(`/${plural(kind)}`, { query: { ...p } }),
  createEntry: (kind: LedgerKind, b: EntryInput) => api.post(`/${plural(kind)}`, b),
  updateEntry: (kind: LedgerKind, id: number, b: Partial<EntryInput>) =>
    api.patch(`/${plural(kind)}/${id}`, b),
  deleteEntry: (kind: LedgerKind, id: number) => api.delete(`/${plural(kind)}/${id}`),
  upload: (kind: LedgerKind, file: File) =>
    api.upload<Attachment>(`/${plural(kind)}/attachments`, file),
  attachmentUrl: (kind: LedgerKind, id: number) =>
    api.get<{ url: string }>(`/${plural(kind)}/${id}/attachment-url`),
  report: <T>(name: string, query: QueryParams) =>
    api.get<T>(`/finance-reports/${name}`, { query }),
  /** Saves the server CSV (`?format=csv`, formula-injection safe) as a file. */
  reportCsv: (name: string, query: QueryParams, fileName: string) =>
    api.download(`/finance-reports/${name}`, fileName, { query: { ...query, format: "csv" } }),
};

export function useHeads(kind: LedgerKind, p: ListParams & { is_active?: boolean }) {
  return useQuery({
    queryKey: financeKeys.heads(kind, p),
    queryFn: () => financeApi.heads(kind, p),
    placeholderData: keepPreviousData,
  });
}

export function useEntries(kind: LedgerKind, p: EntryListParams) {
  return useQuery({
    queryKey: financeKeys.entries(kind, p),
    queryFn: () => financeApi.entries(kind, p),
    placeholderData: keepPreviousData,
  });
}

export function useReport<T>(name: string, query: QueryParams, enabled: boolean) {
  return useQuery({
    queryKey: financeKeys.report(name, query),
    queryFn: () => financeApi.report<T>(name, query),
    enabled,
  });
}

export function useFinanceMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: financeKeys.all }),
  });
}

export async function openAttachment(kind: LedgerKind, id: number): Promise<void> {
  const { url } = await financeApi.attachmentUrl(kind, id);
  window.open(url, "_blank", "noopener,noreferrer");
}
