import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OnlineExamsPage } from "@/features/online-exams/components/online-exams-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("onlineExams");
  return { title: t("online_exams") };
}

export default function Page() {
  return <OnlineExamsPage />;
}
