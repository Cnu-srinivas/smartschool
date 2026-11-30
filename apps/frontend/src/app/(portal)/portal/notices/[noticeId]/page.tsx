import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { PortalNoticeDetailPage } from "@/features/portal/components/notices-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.notices") };
}

export default async function Page({ params }: { params: Promise<{ noticeId: string }> }) {
  const { noticeId } = await params;
  const id = Number(noticeId);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <PortalNoticeDetailPage noticeId={id} />;
}
