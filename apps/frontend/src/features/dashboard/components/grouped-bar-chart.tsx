import { cn } from "@/lib/utils";

import type { SeriesPoint } from "../schemas";

const FILLS = ["fill-primary", "fill-chart-3", "fill-chart-2", "fill-chart-4"];
const SWATCHES = ["bg-primary", "bg-chart-3", "bg-chart-2", "bg-chart-4"];

interface GroupedBarChartProps {
  data: SeriesPoint[];
  keys: string[];
  label: string;
  keyLabel: (key: string) => string;
  formatValue?: (value: number) => string;
}

/**
 * Grouped horizontal bars (several values per label, e.g. fees collected vs expenses) without
 * a chart library. Each label is a list item with one labelled bar per key; bar widths are
 * decorative, the values are text.
 */
export function GroupedBarChart({
  data,
  keys,
  label,
  keyLabel,
  formatValue = String,
}: GroupedBarChartProps) {
  const max = Math.max(1, ...data.flatMap((d) => keys.map((k) => d.values?.[k] ?? 0)));
  return (
    <div className="grid gap-3">
      <ul className="flex flex-wrap gap-3 text-xs text-muted-foreground" aria-hidden>
        {keys.map((key, i) => (
          <li key={key} className="flex items-center gap-1">
            <span
              className={cn("inline-block size-2.5 rounded-sm", SWATCHES[i % SWATCHES.length])}
            />
            {keyLabel(key)}
          </li>
        ))}
      </ul>
      <ul className="grid max-h-96 gap-2 overflow-y-auto" aria-label={label}>
        {data.map((point) => (
          <li
            key={point.label}
            className="grid grid-cols-[minmax(0,4rem)_1fr] items-center gap-2 text-sm"
          >
            <span className="truncate text-muted-foreground" title={point.label}>
              {point.label}
            </span>
            <div className="grid gap-1">
              {keys.map((key, i) => {
                const value = point.values?.[key] ?? 0;
                return (
                  <div key={key} className="grid grid-cols-[1fr_auto] items-center gap-2">
                    <svg
                      className="h-2 w-full overflow-visible"
                      viewBox="0 0 100 10"
                      preserveAspectRatio="none"
                      aria-hidden
                      focusable="false"
                    >
                      <rect x="0" y="0" width="100" height="10" rx="2" className="fill-muted" />
                      <rect
                        x="0"
                        y="0"
                        width={Math.round((value / max) * 100)}
                        height="10"
                        rx="2"
                        className={FILLS[i % FILLS.length]}
                      />
                    </svg>
                    <span className="text-end text-xs tabular-nums">
                      <span className="sr-only">{keyLabel(key)}: </span>
                      {formatValue(value)}
                    </span>
                  </div>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
