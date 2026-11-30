import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { IdCardTemplatesPage } from "@/features/certificates/components/id-card-templates-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("certificates");
  return { title: t("student_cards_title") };
}

export default function Page() {
  return <IdCardTemplatesPage kind="student" />;
}
