import type { SeriesPoint } from "../schemas";

interface BarChartProps {
  data: SeriesPoint[];
  label: string;
  formatValue?: (value: number) => string;
  maxBars?: number;
}

/**
 * Accessible horizontal bar chart without a chart library: each bar is a row with its label
 * and value as text; the bar width is decorative. Screen readers get a real list.
 */
export function BarChart({ data, label, formatValue = String, maxBars = 12 }: BarChartProps) {
  const rows = data.slice(0, maxBars);
  const max = Math.max(1, ...rows.map((d) => d.value));
  return (
    <ul className="grid gap-2" aria-label={label}>
      {rows.map((point) => {
        const pct = Math.round((point.value / max) * 100);
        return (
          <li
            key={point.label}
            className="grid grid-cols-[minmax(0,8rem)_1fr_auto] items-center gap-2 text-sm"
          >
            <span className="truncate text-muted-foreground" title={point.label}>
              {point.label}
            </span>
            <svg
              className="h-3 w-full overflow-visible"
              viewBox="0 0 100 10"
              preserveAspectRatio="none"
              aria-hidden
              focusable="false"
            >
              <rect x="0" y="0" width="100" height="10" rx="2" className="fill-muted" />
              <rect x="0" y="0" width={pct} height="10" rx="2" className="fill-primary" />
            </svg>
            <span className="text-end font-medium tabular-nums">{formatValue(point.value)}</span>
          </li>
        );
      })}
    </ul>
  );
}
