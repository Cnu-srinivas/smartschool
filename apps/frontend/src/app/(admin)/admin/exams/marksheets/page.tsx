import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PrintTemplatesPage } from "@/features/exams/components/print-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("marksheet_design_title") };
}

export default function Page() {
  return <PrintTemplatesPage kind="marksheet" />;
}
