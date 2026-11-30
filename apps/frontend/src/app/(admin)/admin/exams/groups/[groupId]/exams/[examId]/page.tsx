import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { ExamPage } from "@/features/exams/components/exam-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("exam") };
}

export default async function Page({ params }: { params: Promise<{ examId: string }> }) {
  const { examId } = await params;
  const id = Number(examId);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <ExamPage examId={id} />;
}
