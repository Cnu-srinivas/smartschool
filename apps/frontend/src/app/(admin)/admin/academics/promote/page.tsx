import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PromotionPage } from "@/features/students/components/promotion-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("students");
  return { title: t("promote_title") };
}

export default function Page() {
  return <PromotionPage />;
}
