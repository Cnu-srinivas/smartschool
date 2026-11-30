"use client";

import { KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";

import { StatusBadge } from "@/components/status-badge";

import type { SecretSource } from "../schemas";

/** "Set (database)" / "Set (environment)" / "Not set" for a write-only secret. */
export function SecretBadge({ isSet, source }: { isSet: boolean; source: SecretSource | null }) {
  const t = useTranslations("systemConfig");
  if (!isSet) return <StatusBadge status="unset" tone="neutral" label={t("secret_not_set")} />;
  return (
    <span className="inline-flex items-center gap-1">
      <KeyRound className="size-3.5 text-muted-foreground" aria-hidden />
      <StatusBadge
        status="set"
        tone="success"
        label={source === "environment" ? t("secret_set_env") : t("secret_set_db")}
      />
    </span>
  );
}
