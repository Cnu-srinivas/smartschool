"use client";

import { useTranslations } from "next-intl";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Skeleton } from "@/components/ui/skeleton";

import { useSchoolSettings } from "../api";
import { SettingsForm } from "./settings-form";

function SettingsContent() {
  const query = useSchoolSettings();
  if (query.isPending) {
    return (
      <div className="space-y-4" aria-busy>
        <Skeleton className="h-9 w-96 max-w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <SettingsForm settings={query.data} />;
}

export function SettingsPage() {
  const t = useTranslations("settings");
  return (
    <RequirePermission perm="general_setting:view">
      <PageHeader title={t("title")} description={t("description")} />
      <SettingsContent />
    </RequirePermission>
  );
}
