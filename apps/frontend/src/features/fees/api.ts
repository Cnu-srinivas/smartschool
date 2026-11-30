import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, isApiError } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  AssignmentPreview,
  AssignmentRequest,
  AssignmentResult,
  CarryForwardPreview,
  CarryForwardRequest,
  CollectPaymentBody,
  FeeDiscount,
  FeeGroup,
  FeeStructure,
  FeeType,
  FineRule,
  Invoice,
  InvoiceListParams,
  InvoiceSummary,
  Payment,
  PaymentListParams,
  ReminderRule,
  ReminderRunResult,
  ResyncResult,
  StudentFeeAccount,
} from "./schemas";

export const feesKeys = {
  all: ["fees"] as const,
  types: (p: object) => [...feesKeys.all, "types", p] as const,
  groups: (p: object) => [...feesKeys.all, "groups", p] as const,
  structures: (p: object) => [...feesKeys.all, "structures", p] as const,
  discounts: (p: object) => [...feesKeys.all, "discounts", p] as const,
  invoices: (p: object) => [...feesKeys.all, "invoices", p] as const,
  invoice: (id: number) => [...feesKeys.all, "invoice", id] as const,
  account: (id: number, asOf?: string) => [...feesKeys.all, "account", id, asOf ?? ""] as const,
  payments: (p: object) => [...feesKeys.all, "payments", p] as const,
  reminders: () => [...feesKeys.all, "reminders"] as const,
  classSections: () => ["class-section-options"] as const,
};

export interface ActiveListParams extends ListParams {
  is_active?: boolean;
}

export interface StructureBody {
  fee_group_id?: number;
  class_id?: number | null;
  class_section_id?: number | null;
  is_active?: boolean;
  lines?: { fee_type_id: number; amount: string; due_date: string; fine_rule: FineRule }[];
}

export type NamedBody = { name: string; description: string | null; is_active: boolean };
export type FeeTypeBody = NamedBody & { code: string };
export type DiscountBody = Omit<FeeDiscount, "id" | "used_count" | "created_at">;

export interface ClassSectionOption {
  id: number;
  class_id: number;
  class_name: string;
  label: string;
  is_active: boolean;
}

export const feesApi = {
  types: (p: ActiveListParams) => api.get<Page<FeeType>>("/fee-types", { query: { ...p } }),
  createType: (b: FeeTypeBody) => api.post<FeeType>("/fee-types", b),
  updateType: (id: number, b: Partial<FeeTypeBody>) => api.patch<FeeType>(`/fee-types/${id}`, b),
  deleteType: (id: number) => api.delete(`/fee-types/${id}`),

  groups: (p: ActiveListParams) => api.get<Page<FeeGroup>>("/fee-groups", { query: { ...p } }),
  createGroup: (b: NamedBody) => api.post<FeeGroup>("/fee-groups", b),
  updateGroup: (id: number, b: Partial<NamedBody>) => api.patch<FeeGroup>(`/fee-groups/${id}`, b),
  deleteGroup: (id: number) => api.delete(`/fee-groups/${id}`),

  structures: (p: ListParams & { fee_group_id?: number; class_section_id?: number }) =>
    api.get<Page<FeeStructure>>("/fee-structures", { query: { ...p } }),
  createStructure: (b: StructureBody) => api.post<FeeStructure>("/fee-structures", b),
  updateStructure: (id: number, b: StructureBody) =>
    api.patch<FeeStructure>(`/fee-structures/${id}`, b),
  deleteStructure: (id: number) => api.delete(`/fee-structures/${id}`),
  resyncStructure: (id: number) => api.post<ResyncResult>(`/fee-structures/${id}/resync`),

  discounts: (p: ActiveListParams) =>
    api.get<Page<FeeDiscount>>("/fee-discounts", { query: { ...p } }),
  createDiscount: (b: DiscountBody) => api.post<FeeDiscount>("/fee-discounts", b),
  updateDiscount: (id: number, b: Partial<DiscountBody>) =>
    api.patch<FeeDiscount>(`/fee-discounts/${id}`, b),
  deleteDiscount: (id: number) => api.delete(`/fee-discounts/${id}`),

  previewAssignment: (b: AssignmentRequest) =>
    api.post<AssignmentPreview>("/fee-assignments/preview", b),
  assign: (b: AssignmentRequest) => api.post<AssignmentResult>("/fee-assignments", b),

  invoices: (p: InvoiceListParams) =>
    api.get<Page<InvoiceSummary>>("/fee-invoices", { query: { ...p } }),
  invoice: (id: number) => api.get<Invoice>(`/fee-invoices/${id}`),
  cancelInvoice: (id: number) => api.delete(`/fee-invoices/${id}`),
  resyncInvoice: (id: number) => api.post<ResyncResult>(`/fee-invoices/${id}/resync`),
  applyDiscount: (id: number, b: { fee_discount_id: number; line_ids?: number[] | null }) =>
    api.post<Invoice>(`/fee-invoices/${id}/discounts`, b),
  removeDiscount: (id: number, applicationId: number) =>
    api.delete<Invoice>(`/fee-invoices/${id}/discounts/${applicationId}`),
  postFines: (id: number, b: { as_of?: string | null }) =>
    api.post<Invoice>(`/fee-invoices/${id}/fines`, b),

  account: (studentId: number, asOf?: string) =>
    api.get<StudentFeeAccount>(`/fee-collection/students/${studentId}`, {
      query: { as_of: asOf },
    }),
  collect: (b: CollectPaymentBody) => api.post<Payment>("/fee-payments", b),
  payments: (p: PaymentListParams) => api.get<Page<Payment>>("/fee-payments", { query: { ...p } }),
  reverse: (id: number, reason: string) =>
    api.post<Payment>(`/fee-payments/${id}/reverse`, { reason }),
  receiptHtml: (id: number) =>
    api.get<string>(`/fee-payments/${id}/receipt`, { query: { format: "html" } }),

  previewCarryForward: (b: CarryForwardRequest) =>
    api.post<CarryForwardPreview>("/fee-carry-forward/preview", b),
  carryForward: (b: CarryForwardRequest) =>
    api.post<{ created: number; skipped: number; invoice_ids: number[] }>("/fee-carry-forward", b),

  reminderRules: () => api.get<ReminderRule[]>("/fee-reminders/rules"),
  saveReminderRules: (rules: ReminderRule[]) =>
    api.put<ReminderRule[]>("/fee-reminders/rules", { rules }),
  runReminders: () => api.post<ReminderRunResult>("/fee-reminders/run"),

  classSections: () =>
    api.get<Page<ClassSectionOption>>("/class-sections", { query: { size: 200 } }),
};

/* ---------------------------------- Queries ---------------------------------- */

export function useFeeTypes(p: ActiveListParams) {
  return useQuery({
    queryKey: feesKeys.types(p),
    queryFn: () => feesApi.types(p),
    placeholderData: keepPreviousData,
  });
}

export function useFeeGroups(p: ActiveListParams) {
  return useQuery({
    queryKey: feesKeys.groups(p),
    queryFn: () => feesApi.groups(p),
    placeholderData: keepPreviousData,
  });
}

export function useFeeStructures(p: ListParams & { class_section_id?: number }) {
  return useQuery({
    queryKey: feesKeys.structures(p),
    queryFn: () => feesApi.structures(p),
    placeholderData: keepPreviousData,
  });
}

export function useFeeDiscounts(p: ActiveListParams, enabled = true) {
  return useQuery({
    queryKey: feesKeys.discounts(p),
    queryFn: () => feesApi.discounts(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useInvoices(p: InvoiceListParams) {
  return useQuery({
    queryKey: feesKeys.invoices(p),
    queryFn: () => feesApi.invoices(p),
    placeholderData: keepPreviousData,
  });
}

export function useStudentAccount(studentId: number | null, asOf?: string) {
  return useQuery({
    queryKey: feesKeys.account(studentId ?? 0, asOf),
    queryFn: () => feesApi.account(studentId as number, asOf),
    enabled: studentId !== null,
  });
}

export function usePayments(p: PaymentListParams) {
  return useQuery({
    queryKey: feesKeys.payments(p),
    queryFn: () => feesApi.payments(p),
    placeholderData: keepPreviousData,
  });
}

export function useReminderRules() {
  return useQuery({ queryKey: feesKeys.reminders(), queryFn: feesApi.reminderRules });
}

/** Class-section options (any staff user) for filters and pickers. */
export function useClassSectionOptions() {
  return useQuery({
    queryKey: feesKeys.classSections(),
    queryFn: feesApi.classSections,
    select: (page) => page.items,
    staleTime: 5 * 60_000,
  });
}

/** Active fee types / groups / discounts for selects (first 200). */
export function useFeeTypeOptions() {
  return useFeeTypes({ size: 200, is_active: true, sort: "name" });
}

export function useFeeGroupOptions() {
  return useFeeGroups({ size: 200, is_active: true, sort: "name" });
}

/** Mutation that invalidates every fees query on success. */
export function useFeesMutation<TVars, TResult = unknown>(fn: (vars: TVars) => Promise<TResult>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: feesKeys.all }),
  });
}

/**
 * Opens the receipt PDF in a new tab (fetched with the bearer token). When the server cannot
 * render PDFs (503 `pdf_unavailable`: WeasyPrint without Pango) the printable HTML version is
 * shown instead.
 */
export async function openReceipt(paymentId: number): Promise<void> {
  const tab = window.open("", "_blank");
  const show = (blob: Blob) => {
    const url = URL.createObjectURL(blob);
    if (tab) tab.location.href = url;
    else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };
  try {
    const { blob } = await api.blob(`/fee-payments/${paymentId}/receipt`, {
      query: { format: "pdf" },
    });
    show(blob);
  } catch (error) {
    if (isApiError(error) && error.status === 503) {
      show(new Blob([await feesApi.receiptHtml(paymentId)], { type: "text/html" }));
      return;
    }
    tab?.close();
    toast.error(isApiError(error) ? error.message : String(error));
  }
}
