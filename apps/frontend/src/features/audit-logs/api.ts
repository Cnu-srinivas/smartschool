import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import type { AuditLog, AuditLogListParams } from "./schemas";

export const auditLogKeys = {
  all: ["audit-logs"] as const,
  list: (params: AuditLogListParams) => [...auditLogKeys.all, "list", params] as const,
};

export const auditLogsApi = {
  list: (params: AuditLogListParams) =>
    api.get<Page<AuditLog>>("/audit-logs", { query: { ...params } }),
};

export function useAuditLogs(params: AuditLogListParams) {
  return useQuery({
    queryKey: auditLogKeys.list(params),
    queryFn: () => auditLogsApi.list(params),
    placeholderData: keepPreviousData,
  });
}
