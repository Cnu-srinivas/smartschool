import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AdmissionsPage } from "@/features/admissions/components/admissions-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admissions");
  return { title: t("title") };
}

export default function Page() {
  return <AdmissionsPage />;
}
