import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PublicApplyPage } from "@/features/admissions/components/public-apply-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admissions");
  return { title: t("apply_title") };
}

export default function Page() {
  return <PublicApplyPage />;
}
