import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PrintPage } from "@/features/exams/components/print-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("admit_card_print_title") };
}

export default function Page() {
  return <PrintPage kind="admit_card" />;
}
