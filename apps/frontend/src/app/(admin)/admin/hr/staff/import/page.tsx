import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StaffImportPage } from "@/features/hr/components/staff-import-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("import_staff") };
}

export default function Page() {
  return <StaffImportPage />;
}
