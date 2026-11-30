"use client";

import { PowerOff, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { Fragment, type ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { ModuleKey, PortalFeatureKey } from "@/config/resources";
import { useFeatureFlags, usePublicSettings } from "@/features/settings/api";
import { isApiError } from "@/lib/api-client";
import { useMe } from "@/lib/auth/auth-provider";
import { usePortalChild } from "@/lib/portal-child";

/**
 * Portal feature check for the signed-in panel (student or parent): the module must be on
 * and the panel's feature toggle must not be off. Cosmetic only; the backend enforces it.
 * Returns `undefined` while the public settings are loading.
 */
export function usePortalFeature(
  feature: PortalFeatureKey | null,
  module: ModuleKey | null,
): boolean | undefined {
  const me = useMe();
  const { isPending } = usePublicSettings();
  const flags = useFeatureFlags();
  if (isPending) return undefined;
  if (module && flags.modules?.[module] === false) return false;
  if (!feature) return true;
  const panel = me.user_type === "parent" ? flags.parentPortal : flags.studentPortal;
  return panel?.[feature] !== false;
}

/** Friendly page for a section the school switched off. */
export function FeatureDisabled({ title }: { title?: string }) {
  const t = useTranslations("portal");
  return (
    <div className="space-y-4">
      {title ? <PageHeader title={title} /> : null}
      <EmptyState
        icon={PowerOff}
        title={t("feature_disabled_title")}
        description={t("feature_disabled_description")}
        action={
          <Button asChild variant="outline">
            <Link href="/portal">{t("back_to_dashboard")}</Link>
          </Button>
        }
      />
    </div>
  );
}

export function isFeatureDisabledError(error: unknown): boolean {
  return (
    isApiError(error) &&
    error.status === 403 &&
    (error.code === "feature_disabled" || error.code === "module_disabled")
  );
}

/** ErrorState that turns "feature disabled" 403s into the friendly page. */
export function PortalErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (isFeatureDisabledError(error)) return <FeatureDisabled />;
  return <ErrorState error={error} onRetry={onRetry} />;
}

export function NoChildren() {
  const t = useTranslations("portal");
  return <EmptyState icon={Users} title={t("no_children")} description={t("no_children_hint")} />;
}

export function SectionSkeleton({ rows = 4 }: { rows?: number }) {
  const t = useTranslations("common");
  return (
    <div className="space-y-3" role="status" aria-label={t("loading")}>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-16 w-full" />
      ))}
    </div>
  );
}

interface PortalSectionProps {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  feature: PortalFeatureKey | null;
  module: ModuleKey | null;
  /** Rendered with the student whose data is shown (the student, or the parent's child). */
  children: (studentId: number) => ReactNode;
}

/**
 * Standard portal page frame: header, feature gate ("not enabled" page when the school turned
 * the section off), and the "no linked children" state for parents.
 */
export function PortalSection({
  title,
  description,
  actions,
  feature,
  module,
  children,
}: PortalSectionProps) {
  const enabled = usePortalFeature(feature, module);
  const { studentId, child } = usePortalChild();
  const t = useTranslations("portal");

  if (enabled === undefined) return <SectionSkeleton />;
  if (!enabled) return <FeatureDisabled title={title} />;

  return (
    <div className="space-y-4">
      <PageHeader
        title={title}
        description={
          child ? (
            <>
              {description ? <>{description} · </> : null}
              {t("viewing_child_name", { name: child.full_name })}
            </>
          ) : (
            description
          )
        }
        actions={studentId !== null ? actions : undefined}
      />
      {studentId === null ? (
        <NoChildren />
      ) : (
        // Keyed by student: switching child resets local page state.
        <Fragment key={studentId}>{children(studentId)}</Fragment>
      )}
    </div>
  );
}
