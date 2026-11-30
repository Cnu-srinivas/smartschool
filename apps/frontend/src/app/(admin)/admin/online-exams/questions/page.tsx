import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { QuestionBankPage } from "@/features/online-exams/components/question-bank-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("onlineExams");
  return { title: t("question_bank") };
}

export default function Page() {
  return <QuestionBankPage />;
}
