import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalTeachersPage } from "@/features/teacher-ratings/components/portal-teachers-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("teacherRatings");
  return { title: t("portal.title") };
}

export default function Page() {
  return <PortalTeachersPage />;
}
