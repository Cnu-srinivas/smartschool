/* Mirrors apps/backend/app/modules/dashboard/schemas.py */

export type WidgetKind = "stat" | "bar" | "donut" | "list";
export type WidgetSize = "sm" | "md" | "lg";
export type WidgetFormat = "number" | "money" | "percent";

export interface SeriesPoint {
  label: string;
  value: number;
  /** Grouped bars (e.g. fees vs expense per month): one number per key of `WidgetData.keys`. */
  values?: Record<string, number>;
}

/** Provider payload; which fields are set depends on `kind` (see backend registry docs). */
export interface WidgetData {
  value?: number | string;
  format?: WidgetFormat;
  hint?: string;
  hint_value?: number | string;
  series?: SeriesPoint[];
  /** Series keys of a grouped bar chart (order = legend order). */
  keys?: string[];
  /** Exact totals per key (decimal strings) for grouped charts. */
  totals?: Record<string, string>;
  items?: { label: string; value: string | number; href?: string }[];
}

export interface DashboardWidget {
  key: string;
  title: string;
  kind: WidgetKind;
  size: WidgetSize;
  order: number;
  data: WidgetData | null;
  error: string | null;
}

export interface DashboardData {
  academic_year_id: number;
  today: string;
  widgets: DashboardWidget[];
}
