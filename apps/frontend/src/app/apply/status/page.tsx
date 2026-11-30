import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PublicStatusPage } from "@/features/admissions/components/public-status-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admissions");
  return { title: t("status_title") };
}

export default function Page() {
  return <PublicStatusPage />;
}
