import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { QueryParams } from "@/lib/api-types";

import type { StudentReportKey } from "./schemas";

export const studentReportKeys = {
  all: ["student-reports"] as const,
  report: (key: StudentReportKey, query: QueryParams) =>
    [...studentReportKeys.all, key, query] as const,
};

export const studentReportsApi = {
  get: <T>(key: StudentReportKey, query: QueryParams) =>
    api.get<T>(`/reports/students/${key}`, { query }),
  /** Server-side CSV of every matching row (up to the export limit). */
  csv: (key: StudentReportKey, query: QueryParams) =>
    api.download(`/reports/students/${key}`, `${key}.csv`, { query: { ...query, format: "csv" } }),
};

/** Drops empty filters so they are not sent as `?x=`. */
export function cleanQuery(query: QueryParams): QueryParams {
  return Object.fromEntries(
    Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== ""),
  );
}

export function useStudentReport<T>(key: StudentReportKey, query: QueryParams, enabled = true) {
  const params = cleanQuery(query);
  return useQuery({
    queryKey: studentReportKeys.report(key, params),
    queryFn: () => studentReportsApi.get<T>(key, params),
    placeholderData: keepPreviousData,
    enabled,
  });
}
