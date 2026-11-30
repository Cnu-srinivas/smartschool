import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { TakeExamPage } from "@/features/online-exams/components/take-exam-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("onlineExams.take");
  return { title: t("title") };
}

export default async function Page({
  params,
}: {
  params: Promise<{ examId: string; attemptId: string }>;
}) {
  const { examId, attemptId } = await params;
  const exam = Number(examId);
  const attempt = Number(attemptId);
  if (!Number.isInteger(exam) || exam <= 0 || !Number.isInteger(attempt) || attempt <= 0) {
    notFound();
  }
  return <TakeExamPage examId={exam} attemptId={attempt} />;
}
