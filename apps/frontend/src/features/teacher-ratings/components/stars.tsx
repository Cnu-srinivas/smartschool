"use client";

import { Star } from "lucide-react";
import { useTranslations } from "next-intl";

import { cn } from "@/lib/utils";

/** Read-only 1-5 stars with an accessible text label. */
export function Stars({ value, className }: { value: number; className?: string }) {
  const t = useTranslations("teacherRatings");
  return (
    <span
      className={cn("inline-flex items-center gap-0.5", className)}
      role="img"
      aria-label={t("stars_label", { value })}
    >
      {[1, 2, 3, 4, 5].map((n) => (
        <Star
          key={n}
          aria-hidden
          className={cn(
            "size-4",
            n <= Math.round(value) ? "fill-amber-400 text-amber-400" : "text-muted-foreground/40",
          )}
        />
      ))}
    </span>
  );
}

/** Star picker: a radio group (arrow keys move between stars). */
export function StarInput({
  value,
  onChange,
  name,
  labelledBy,
  disabled,
}: {
  value: number | null;
  onChange: (value: number) => void;
  name: string;
  labelledBy?: string;
  disabled?: boolean;
}) {
  const t = useTranslations("teacherRatings");
  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className="flex items-center gap-1">
      {[1, 2, 3, 4, 5].map((n) => (
        <label key={n} className="cursor-pointer">
          <input
            type="radio"
            name={name}
            value={n}
            checked={value === n}
            disabled={disabled}
            onChange={() => onChange(n)}
            className="peer sr-only"
            aria-label={t("stars_label", { value: n })}
          />
          <Star
            aria-hidden
            className={cn(
              "size-7 rounded-sm transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-ring",
              value !== null && n <= value
                ? "fill-amber-400 text-amber-400"
                : "text-muted-foreground/50 hover:text-amber-400",
            )}
          />
        </label>
      ))}
    </div>
  );
}
