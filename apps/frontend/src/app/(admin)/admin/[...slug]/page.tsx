import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { ComingSoon } from "@/components/layout/coming-soon";
import { findActiveNav } from "@/lib/navigation";

/**
 * Catch-all for navigation items that have no page yet (status "planned").
 * A real route added by a module (e.g. app/(admin)/admin/students/page.tsx) takes
 * precedence automatically.
 */
export default async function PlannedPage({ params }: { params: Promise<{ slug: string[] }> }) {
  const { slug } = await params;
  const pathname = `/admin/${slug.join("/")}`;
  const { group, item } = findActiveNav(pathname);
  if (!group || !item) notFound();

  const t = await getTranslations("nav");
  return (
    <ComingSoon
      title={t(`items.${item.key}`)}
      groupLabel={t(`groups.${group.key}`)}
      backHref="/admin"
    />
  );
}
