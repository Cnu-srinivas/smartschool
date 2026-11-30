import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { ExamDetailPage } from "@/features/online-exams/components/exam-detail-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("onlineExams");
  return { title: t("online_exams") };
}

export default async function Page({ params }: { params: Promise<{ examId: string }> }) {
  const { examId } = await params;
  const id = Number(examId);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <ExamDetailPage examId={id} />;
}
