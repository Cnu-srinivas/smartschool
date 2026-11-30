import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { feesKeys } from "@/features/fees/api";
import type { AllocationInput } from "@/features/fees/schemas";
import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type { Gateway, GatewayProvider, OfflineSubmission, PaymentIntent } from "./schemas";

export const paymentsKeys = {
  all: ["payments"] as const,
  gateways: () => [...paymentsKeys.all, "gateways"] as const,
  intents: (p: object) => [...paymentsKeys.all, "intents", p] as const,
  offline: (p: object) => [...paymentsKeys.all, "offline", p] as const,
};

export interface OfflineListParams extends ListParams {
  status?: "pending" | "approved" | "rejected";
}

export interface IntentListParams extends ListParams {
  status?: PaymentIntent["status"];
  provider?: GatewayProvider;
}

export const paymentsApi = {
  gateways: () => api.get<Gateway[]>("/payments/gateways"),
  updateGateway: (
    provider: GatewayProvider,
    body: { is_enabled?: boolean; display_name?: string | null },
  ) => api.patch<Gateway>(`/payments/gateways/${provider}`, body),
  intents: (p: IntentListParams) =>
    api.get<Page<PaymentIntent>>("/payments/intents", { query: { ...p } }),
  recheck: (id: number) => api.post<PaymentIntent>(`/payments/intents/${id}/recheck`),
  offline: (p: OfflineListParams) =>
    api.get<Page<OfflineSubmission>>("/offline-payments", { query: { ...p } }),
  approve: (id: number, body: { allocations?: AllocationInput[] | null; note?: string | null }) =>
    api.post<OfflineSubmission>(`/offline-payments/${id}/approve`, body),
  reject: (id: number, note: string) =>
    api.post<OfflineSubmission>(`/offline-payments/${id}/reject`, { note }),
};

export function useGateways() {
  return useQuery({ queryKey: paymentsKeys.gateways(), queryFn: paymentsApi.gateways });
}

export function useIntents(p: IntentListParams) {
  return useQuery({
    queryKey: paymentsKeys.intents(p),
    queryFn: () => paymentsApi.intents(p),
    placeholderData: keepPreviousData,
  });
}

export function useOfflineSubmissions(p: OfflineListParams) {
  return useQuery({
    queryKey: paymentsKeys.offline(p),
    queryFn: () => paymentsApi.offline(p),
    placeholderData: keepPreviousData,
  });
}

export function usePaymentsMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: paymentsKeys.all });
      await qc.invalidateQueries({ queryKey: feesKeys.all });
    },
  });
}

/** Opens the bank slip through a short-lived signed URL (permission checked by the API). */
export async function openSlip(submissionId: number): Promise<void> {
  const { url } = await api.get<{ url: string }>(`/offline-payments/${submissionId}/slip-url`);
  window.open(url, "_blank", "noopener,noreferrer");
}
