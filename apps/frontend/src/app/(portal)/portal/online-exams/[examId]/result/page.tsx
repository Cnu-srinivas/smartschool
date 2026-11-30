import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { PortalOnlineResultPage } from "@/features/online-exams/components/portal-online-exams";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("onlineExams.portal");
  return { title: t("result_title") };
}

export default async function Page({ params }: { params: Promise<{ examId: string }> }) {
  const { examId } = await params;
  const id = Number(examId);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <PortalOnlineResultPage examId={id} />;
}
