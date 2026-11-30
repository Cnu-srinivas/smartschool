import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { MemberDetailPage } from "@/features/library/components/member-detail-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("members.detail_title") };
}

export default async function Page({ params }: { params: Promise<{ memberId: string }> }) {
  const { memberId } = await params;
  const value = Number(memberId);
  if (!Number.isInteger(value) || value <= 0) notFound();
  return <MemberDetailPage memberId={value} />;
}
