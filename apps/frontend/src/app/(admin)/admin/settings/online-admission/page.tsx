import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AdmissionSettingsPage } from "@/features/admissions/components/admission-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admissions");
  return { title: t("settings_title") };
}

export default function Page() {
  return <AdmissionSettingsPage />;
}
