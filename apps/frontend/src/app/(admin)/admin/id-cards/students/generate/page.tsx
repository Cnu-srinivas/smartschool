import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { GenerateIdCardsPage } from "@/features/certificates/components/generate-id-cards-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("certificates");
  return { title: t("generate_student_cards") };
}

export default function Page() {
  return <GenerateIdCardsPage kind="student" />;
}
