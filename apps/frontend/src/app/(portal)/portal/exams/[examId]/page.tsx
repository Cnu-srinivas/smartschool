import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { PortalExamResultPage } from "@/features/portal/components/exams-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("exams.result_title") };
}

export default async function Page({ params }: { params: Promise<{ examId: string }> }) {
  const { examId } = await params;
  const id = Number(examId);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <PortalExamResultPage examId={id} />;
}
