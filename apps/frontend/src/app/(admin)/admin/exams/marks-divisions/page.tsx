import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MarkDivisionsPage } from "@/features/exams/components/mark-divisions-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("divisions_title") };
}

export default function Page() {
  return <MarkDivisionsPage />;
}
