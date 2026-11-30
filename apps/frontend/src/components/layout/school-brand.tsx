"use client";

import { GraduationCap } from "lucide-react";
import { useTranslations } from "next-intl";

import { usePublicSettings } from "@/features/settings/api";
import { cn } from "@/lib/utils";

/** School logo + name from public settings (falls back to the app name). */
export function SchoolBrand({
  className,
  compact = false,
}: {
  className?: string;
  compact?: boolean;
}) {
  const t = useTranslations("common");
  const { data } = usePublicSettings();
  const name = data?.name || t("app_name");
  return (
    <div className={cn("flex min-w-0 items-center gap-2", className)}>
      <div className="flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-primary text-primary-foreground">
        {data?.logo_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- API-served signed URL
          <img src={data.logo_url} alt="" className="size-full bg-background object-contain" />
        ) : (
          <GraduationCap className="size-5" aria-hidden />
        )}
      </div>
      {compact ? (
        <span className="sr-only">{name}</span>
      ) : (
        <span className="truncate font-semibold">{name}</span>
      )}
    </div>
  );
}
