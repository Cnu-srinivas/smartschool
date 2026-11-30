import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StudentProfileUpdatePage } from "@/features/custom-fields/components/student-profile-update-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("customFields");
  return { title: t("profile_title") };
}

export default function Page() {
  return <StudentProfileUpdatePage />;
}
