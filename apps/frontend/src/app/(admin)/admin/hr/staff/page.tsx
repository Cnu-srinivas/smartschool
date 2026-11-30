import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StaffListPage } from "@/features/hr/components/staff-list-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("staff_directory") };
}

export default function Page() {
  return <StaffListPage />;
}
