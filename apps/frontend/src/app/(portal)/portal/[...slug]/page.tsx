import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { ComingSoon } from "@/components/layout/coming-soon";
import { PORTAL_NAVIGATION } from "@/config/portal-navigation";

export default async function PortalPlannedPage({
  params,
}: {
  params: Promise<{ slug: string[] }>;
}) {
  const { slug } = await params;
  const pathname = `/portal/${slug.join("/")}`;
  const item = PORTAL_NAVIGATION.find(
    (entry) => entry.href !== "/portal" && pathname.startsWith(entry.href),
  );
  if (!item) notFound();

  const t = await getTranslations("portal");
  return <ComingSoon title={t(`nav.${item.key}`)} backHref="/portal" />;
}
