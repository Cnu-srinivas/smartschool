import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";

import type { DashboardData } from "./schemas";

export const dashboardKeys = {
  all: ["dashboard"] as const,
  widgets: () => [...dashboardKeys.all, "widgets"] as const,
};

export const dashboardApi = {
  widgets: () => api.get<DashboardData>("/dashboard/widgets"),
};

/** Widgets the current user may see (the academic year comes from the top-bar header). */
export function useDashboardWidgets() {
  return useQuery({
    queryKey: dashboardKeys.widgets(),
    queryFn: dashboardApi.widgets,
    staleTime: 60_000,
  });
}
