"use client";

import { useFormatters } from "@/lib/use-formatters";
import { cn } from "@/lib/utils";

/** Renders a decimal string ("1250.00") in the school's currency. */
export function Money({
  value,
  className,
}: {
  value: string | number | null | undefined;
  className?: string;
}) {
  const { money } = useFormatters();
  return (
    <span className={cn("tabular-nums", className)} dir="ltr">
      {money(value)}
    </span>
  );
}
