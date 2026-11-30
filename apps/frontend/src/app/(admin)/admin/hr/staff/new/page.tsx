import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StaffFormPage } from "@/features/hr/components/staff-form-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("add_staff") };
}

export default function Page() {
  return <StaffFormPage />;
}
